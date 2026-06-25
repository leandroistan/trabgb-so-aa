# Simulador de Paginação Virtual

**Disciplina:** Análise e Aplicação de Sistemas Operacionais — UNISINOS  
**Trabalho Prático II**

---

## Descrição

Simulador de um sistema fictício de gerenciamento de memória virtual com MMU, tabela de páginas e algoritmo de substituição **Clock (Segunda Chance)**. Implementado em Python com múltiplos processos leves (threads).

---

## Configuração do Sistema Fictício

| Parâmetro | Valor |
|---|---|
| Memória principal | 64 KB → **8 frames** de 8 KB |
| Memória virtual | 1 MB → **128 páginas** de 8 KB |
| Tamanho de página/frame | 8 KB (8.192 bytes) |
| Bits de endereço virtual | 7 bits (página) + 13 bits (offset) |
| Processos leves | ≥ 2 threads Python |
| Algoritmo de substituição | **Clock (Segunda Chance)** |

---

## Estrutura dos Arquivos

```
simulator/
├── memory.py   # Modelos de memória física (frames) e virtual (páginas)
├── mmu.py      # MMU: tabela de páginas, tradução VA→PA, Clock
├── process.py  # LightweightProcess: thread que gera acessos à memória
├── main.py     # Orquestrador, saída formatada, relatório final
└── README.md
```

---

## Como Executar

```bash
# Python 3.10+ recomendado (usa union types como list[int] | None)
python3 main.py
```

Saída gerada:
- **Terminal**: log colorido em tempo real + relatório final
- **simulation_log.txt**: log completo sem códigos ANSI (para revisão)

---

## Arquitetura

### `memory.py`
- **`VirtualMemory`**: espaço de 1 MB por processo; gera conteúdo simulado determinista por página (label legível + bytes aleatórios com seed por `owner × page_number`)
- **`Frame`**: unidade de 8 KB da memória principal; contém `ref_bit` para o algoritmo Clock; método `load()` / `evict()`
- **`PhysicalMemory`**: 8 frames; expõe `find_free_frame()` e `snapshot()`

### `mmu.py`
- **`PageTableEntry`**: entrada da tabela de páginas (`valid`, `frame_id`, `ref_bit`)
- **`MMU`**: única instância compartilhada por todas as threads
  - `threading.Lock` garante **exclusão mútua** durante traduções e page faults
  - `translate(owner, virtual_address, virtual_memory)` — fluxo completo:
    1. Decompõe VA em `page_number` e `offset`
    2. Consulta tabela de páginas do processo
    3. **HIT** → atualiza `ref_bit`, retorna endereço físico e byte
    4. **PAGE FAULT** → verifica frame livre (caminho A) ou executa Clock (caminho B)
  - `_clock_replace()` — algoritmo Clock com ponteiro circular

### `process.py`
- **`LightweightProcess(Thread)`**: gera `N` acessos a endereços virtuais aleatórios dentro de `[0, 1 MB)`, chama `mmu.translate()` e reporta cada resultado via callback thread-safe

### `main.py`
- Instancia memória física, MMU e processos leves
- `threading.Lock` adicional protege a escrita no terminal
- Relatório final: estatísticas globais, estado dos frames, tabela de páginas por processo

---

## Algoritmo de Substituição: Clock (Segunda Chance)

**Por que Clock e não FIFO ou LRU?**

| Algoritmo | Critério de substituição | Custo |
|---|---|---|
| FIFO | Mais antiga na memória | O(1), mas ignora recência de uso |
| LRU | Menos recentemente usada | Precisa rastrear timestamps de todos os acessos |
| **Clock** | Primeira com `ref_bit = 0` | O(n) no pior caso, sem timestamps |

**Como funciona:**

1. Cada frame possui um `ref_bit` (0 ou 1).
2. Toda vez que uma página é acessada (hit ou carga), `ref_bit ← 1`.
3. Na substituição, um ponteiro circular percorre os frames:
   - `ref_bit == 1` → zera o bit, avança o ponteiro (concede segunda chance)
   - `ref_bit == 0` → **este frame é a vítima**
4. No pior caso o ponteiro dá uma volta completa zerando todos os bits e escolhe o primeiro.

**Justificativa:** o Clock é o algoritmo adotado em sistemas operacionais reais (o Linux usa a variante NRU/clock na gestão do page cache). Ele aproxima o comportamento do LRU com custo constante por substituição, equilibrando precisão e eficiência — escolha coerente para uma simulação didática que se aproxima de um SO real.

---

## Fluxo da MMU (conforme enunciado)

```
Processo
   │
   ▼ endereço virtual (VA)
  MMU
   │ decompõe: página = VA ÷ 8192 │ offset = VA mod 8192
   │ consulta tabela de páginas
   ├─ página presente? ──SIM──► lê byte ► mostra conteúdo
   │
   └─ NÃO ──► FALTA DE PÁGINA
               ├─ frame livre? ──SIM──► carrega ► atualiza tabela ► mostra conteúdo
               └─ NÃO ──────────────► Clock escolhe vítima ► evict ► carrega ► mostra
```

---

## Exemplo de Saída

```
[P1 #01] │ VA=0x00A5CD6  PG=082  OFF=7382
  ✖ PAGE FAULT
    → frame livre alocado
    → carregado: frame=0  PA=0x01CD6  byte=0x5B( 91)

[P2 #01] │ VA=0x00223E9  PG=017  OFF=1001
  ✖ PAGE FAULT
    → frame livre alocado
    → carregado: frame=1  PA=0x023E9  byte=0x4E( 78)

[P2 #03] │ VA=0x00D3948  PG=105  OFF=6472
  ✖ PAGE FAULT
    → substituiu P1|PG082 (Clock)
    → carregado: frame=0  PA=0x01948  byte=0x44( 68)
```

---

## Por que Python?

- **`threading`** nativo atende diretamente ao requisito de *processos leves*
- **`threading.Lock`** implementa exclusão mútua real na MMU — condição de corrida demonstrável
- Legibilidade do código favorece a **apresentação oral** (critério 1 da avaliação)
- Sem exigência de performance de hardware real: Python é a linguagem ideal para **simulação didática**
- Estruturas nativas (`list`, `dict`) modelam frames e tabela de páginas de forma direta e auditável

---

## Checklist de Requisitos (Avaliação)

| # | Critério | Atendido em |
|---|---|---|
| 1 | Clareza da apresentação oral | README + código comentado |
| 2 | Aderência ao enunciado | Todos os parâmetros respeitados |
| 3 | Modelagem da memória virtual (1 MB / 128 páginas) | `VirtualMemory` em `memory.py` |
| 4 | Modelagem da memória principal (64 KB / 8 frames) | `PhysicalMemory` + `Frame` em `memory.py` |
| 5 | Tabela de páginas | `PageTableEntry` + `MMU.page_tables` em `mmu.py` |
| 6 | Tradução VA → PA pela MMU | `MMU.translate()` em `mmu.py` |
| 7 | Detecção e tratamento de page fault | Caminhos A e B em `MMU.translate()` |
| 8 | Carregamento com frame livre e atualização da tabela | Caminho A em `MMU.translate()` |
| 9 | Algoritmo de substituição (Clock) | `MMU._clock_replace()` em `mmu.py` |
| 10 | Visualização dos resultados | Saída em tempo real + relatório final + log |
