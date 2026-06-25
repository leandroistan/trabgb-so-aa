"""
main.py — Orquestrador do Simulador de Paginação Virtual

Fluxo completo:
  1. Instancia memória física (64 KB / 8 frames) e MMU
  2. Cria N processos leves (threads) cada um com tamanho entre [1 byte, 1 MB]
  3. Cada thread gera instruções (READ/WRITE/EXEC) com endereço virtual
  4. A instrução gerada é mostrada na saída padrão
  5. A MMU traduz o endereço e exibe o conteúdo do processo no endereço
  6. Relatório final: estatísticas, frames, tabela de páginas por processo
  7. Log salvo em simulation_log.txt para publicação no GitHub

Por que Python?
  • threading nativo atende diretamente ao requisito de processos leves
  • threading.Lock garante exclusão mútua real na MMU
  • Legibilidade favorece a apresentação oral
  • Sem exigência de performance real
"""

import threading
import time
import sys
import os
import textwrap

from memory import PhysicalMemory, NUM_FRAMES, NUM_PAGES, PAGE_SIZE, VIRTUAL_SIZE
from mmu    import MMU
from process import LightweightProcess

# ─── Configurações de Apresentação ────────────────────────────────────────────
INTERACTIVE_MODE = True  

# ─── ANSI Colors ──────────────────────────────────────────────────────────────
def _supports_color():
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()

USE_COLOR = _supports_color()

class C:
    RESET   = "\033[0m"  if USE_COLOR else ""
    BOLD    = "\033[1m"  if USE_COLOR else ""
    DIM     = "\033[2m"  if USE_COLOR else ""
    RED     = "\033[91m" if USE_COLOR else ""
    GREEN   = "\033[92m" if USE_COLOR else ""
    YELLOW  = "\033[93m" if USE_COLOR else ""
    CYAN    = "\033[96m" if USE_COLOR else ""
    MAGENTA = "\033[95m" if USE_COLOR else ""
    BLUE    = "\033[94m" if USE_COLOR else ""
    WHITE   = "\033[97m" if USE_COLOR else ""

PROC_COLORS = [C.CYAN, C.MAGENTA, C.YELLOW, C.GREEN, C.BLUE]

INSTR_COLOR = {
    "READ" : C.BLUE,
    "WRITE": C.YELLOW,
    "EXEC" : C.MAGENTA,
}

# ─── Lock de saída ────────────────────────────────────────────────────────────
_print_lock = threading.Lock()
_log_lines: list[str] = []

def _emit(line: str, raw: str = None, wait_for_input: bool = False):
    with _print_lock:
        print(line)
        _log_lines.append(raw if raw is not None else line)
        
        if wait_for_input and INTERACTIVE_MODE:
            input(f"{C.DIM}  >>> Pressione [ENTER] para continuar...{C.RESET}")

            if USE_COLOR:
                print("\033[F\033[K", end="")


# ─── Formatação de eventos ────────────────────────────────────────────────────
def make_output_callback(proc_color: str):
    def callback(event: dict):
        owner      = event["owner"]
        seq        = event["seq"]
        instr_type = event.get("instr_type", "READ")
        vaddr      = event["virtual_address"]
        pg         = event["page_number"]
        off        = event["offset"]
        frame      = event["frame_id"]
        paddr      = event["physical_address"]
        bval       = event["byte_value"]
        content    = event.get("page_content_label", "")
        fault      = event["page_fault"]
        r_own      = event["replaced_owner"]
        r_pg       = event["replaced_page"]
        proc_size  = event.get("process_size", VIRTUAL_SIZE)

        ic  = INSTR_COLOR.get(instr_type, C.WHITE)
        sep = f"{C.DIM}│{C.RESET}"
        pfx = f"{proc_color}{C.BOLD}[{owner} #{seq:02d}]{C.RESET}"

        instr_line = (
            f"{pfx} {sep} "
            f"INSTR {ic}{C.BOLD}{instr_type:<5}{C.RESET} "
            f"VA={C.WHITE}0x{vaddr:07X}{C.RESET}  "
            f"PG={C.CYAN}{pg:03d}{C.RESET}  OFF={off:04d}"
        )
        instr_raw = (
            f"[{owner} #{seq:02d}] | INSTR {instr_type:<5} "
            f"VA=0x{vaddr:07X}  PG={pg:03d}  OFF={off:04d}"
        )

        if not fault:
            result_line = (
                f"  {C.GREEN}✔ HIT{C.RESET}  "
                f"frame={C.GREEN}{frame}{C.RESET}  "
                f"PA=0x{paddr:05X}  "
                f"byte=0x{bval:02X}({bval:3d})  "
                f"conteúdo={C.WHITE}{content}{C.RESET}"
            )
            result_raw = (
                f"  HIT    frame={frame}  PA=0x{paddr:05X}  "
                f"byte=0x{bval:02X}({bval:3d})  conteúdo={content}"
            )
            _emit(instr_line + "\n" + result_line,
                  instr_raw  + "\n" + result_raw,
                  wait_for_input=True)
        else:
            fault_line = f"  {C.RED}✖ FALTA DE PÁGINA (page fault){C.RESET}"
            fault_raw  = "  FALTA DE PÁGINA (page fault)"

            if r_own is not None:
                action     = (f"  {C.YELLOW}  → Clock: substituiu "
                              f"{r_own}|PG{r_pg:03d} → frame {frame}{C.RESET}")
                action_raw = f"  → Clock: substituiu {r_own}|PG{r_pg:03d} → frame {frame}"
            else:
                action     = f"  {C.YELLOW}  → frame livre {frame} alocado{C.RESET}"
                action_raw = f"  → frame livre {frame} alocado"

            loaded     = (f"  {C.GREEN}  → página carregada: "
                          f"PA=0x{paddr:05X}  "
                          f"byte=0x{bval:02X}({bval:3d})  "
                          f"conteúdo={C.WHITE}{content}{C.RESET}{C.GREEN}{C.RESET}")
            loaded_raw = (f"  → página carregada: PA=0x{paddr:05X}  "
                          f"byte=0x{bval:02X}({bval:3d})  conteúdo={content}")

            full     = "\n".join([instr_line, fault_line, action, loaded])
            full_raw = "\n".join([instr_raw,  fault_raw,  action_raw, loaded_raw])
            _emit(full, full_raw, wait_for_input=True)

    return callback


# ─── Relatório final ──────────────────────────────────────────────────────────
def print_report(mmu: MMU, processes: list[LightweightProcess]):
    sep = "─" * 72

    def h(title: str):
        _emit(f"\n{C.BOLD}{C.WHITE}{sep}{C.RESET}", sep)
        _emit(f"{C.BOLD}{C.WHITE}  {title}{C.RESET}", f"  {title}")
        _emit(f"{C.BOLD}{C.WHITE}{sep}{C.RESET}", sep)

    # ── Processos e seus tamanhos
    h("PROCESSOS LEVES")
    hdr = f"  {'Processo':<10}  {'Tamanho (bytes)':>18}  {'Tamanho (KB)':>13}"
    _emit(f"{C.DIM}{hdr}{C.RESET}", hdr)
    for p in processes:
        kb = p.process_size / 1024
        row  = f"  {p.proc_name:<10}  {p.process_size:>18,}  {kb:>12.2f}"
        rowc = (f"  {C.CYAN}{p.proc_name:<10}{C.RESET}  "
                f"{p.process_size:>18,}  {kb:>12.2f}")
        _emit(rowc, row)

    # ── Estatísticas globais
    h("ESTATÍSTICAS GLOBAIS")
    s = mmu.get_stats()
    total    = s["hits"] + s["page_faults"]
    hit_rate = s["hits"] / total * 100 if total else 0.0

    pairs = [
        (f"  Instruções geradas", f"{total}"),
        (f"  Hits             ", f"{s['hits']}",       C.GREEN),
        (f"  Page Faults      ", f"{s['page_faults']}", C.RED),
        (f"  Substituições    ", f"{s['replacements']} (algoritmo Clock)", C.YELLOW),
        (f"  Taxa de hit      ", f"{hit_rate:.1f}%"),
    ]
    for item in pairs:
        label, val = item[0], item[1]
        color = item[2] if len(item) > 2 else C.WHITE
        _emit(f"{label}: {color}{val}{C.RESET}", f"{label}: {val}")

    # ── Estado final da memória principal
    h("ESTADO FINAL DA MEMÓRIA PRINCIPAL  (64 KB / 8 frames de 8 KB)")
    hdr2 = f"  {'Frame':>5}  {'Status':<8}  {'Processo':<8}  {'Página':>6}  ref_bit"
    _emit(f"{C.DIM}{hdr2}{C.RESET}", hdr2)
    for f in mmu.physical_memory.snapshot():
        if f["occupied"]:
            row  = (f"  {f['frame_id']:>5}  {'OCUPADO':<8}  "
                    f"{f['owner']:<8}  PG{f['page']:03d}    {f['ref_bit']}")
            rowc = (f"  {C.GREEN}{f['frame_id']:>5}{C.RESET}  OCUPADO   "
                    f"{C.CYAN}{f['owner']:<8}{C.RESET}  "
                    f"PG{f['page']:03d}    {f['ref_bit']}")
        else:
            row  = f"  {f['frame_id']:>5}  {'LIVRE':<8}"
            rowc = f"  {f['frame_id']:>5}  {C.DIM}LIVRE{C.RESET}"
        _emit(rowc, row)

    # ── Tabela de páginas por processo
    for proc in processes:
        h(f"TABELA DE PÁGINAS  —  {proc.proc_name}  "
          f"(tamanho: {proc.process_size:,} bytes)")
        summary = mmu.get_page_table_summary(proc.proc_name)
        if not summary:
            _emit("  (nenhuma página em memória)", "  (nenhuma página em memória)")
        else:
            hdr3 = f"  {'Página':>6}  {'Frame':>5}  ref_bit"
            _emit(f"{C.DIM}{hdr3}{C.RESET}", hdr3)
            for e in summary:
                row  = f"  PG{e['page']:03d}    {e['frame']:>5}    {e['ref']}"
                rowc = (f"  {C.CYAN}PG{e['page']:03d}{C.RESET}  "
                        f"  {C.GREEN}{e['frame']:>5}{C.RESET}    {e['ref']}")
                _emit(rowc, row)

    # ── Configuração do sistema
    h("CONFIGURAÇÃO DO SISTEMA FICTÍCIO")
    cfg = [
        f"  Memória principal : 64 KB  →  {NUM_FRAMES} frames de {PAGE_SIZE//1024} KB",
        f"  Memória virtual   : 1 MB   →  {NUM_PAGES} páginas de {PAGE_SIZE//1024} KB",
        f"  Endereçamento VA  : {NUM_PAGES.bit_length()-1} bits (página) + "
        f"{(PAGE_SIZE-1).bit_length()} bits (offset) = 20 bits totais",
        f"  Algoritmo         : Clock (Segunda Chance) — não é FIFO nem LRU",
        f"  Processos leves   : {len(processes)} threads Python (threading.Thread)",
        f"  Exclusão mútua    : threading.Lock na MMU",
        f"  Linguagem         : Python 3.x",
    ]
    for l in cfg:
        _emit(l)

    _emit(f"\n{C.DIM}  Log salvo em: simulation_log.txt{C.RESET}",
          "  Log salvo em: simulation_log.txt")


# ─── Salvamento do log ────────────────────────────────────────────────────────
def save_log():
    path = os.path.join(os.path.dirname(__file__), "simulation_log.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(_log_lines))
    return path


# ─── Entrypoint ───────────────────────────────────────────────────────────────
def main():
    banner = (
        f"\n{C.BOLD}{C.WHITE}"
        "╔═══════════════════════════════════════════════════════════════════════╗\n"
        "║          SIMULADOR DE PAGINAÇÃO VIRTUAL  —  UNISINOS / SO             ║\n"
        "║  Memória Principal : 64 KB  (8 frames × 8 KB)                         ║\n"
        "║  Memória Virtual   :  1 MB  (128 páginas × 8 KB)                      ║\n"
        "║  Processos leves   : threads Python com Lock (exclusão mútua)         ║\n"
        "║  Substituição      : Clock (Segunda Chance)                           ║\n"
       f"╚═══════════════════════════════════════════════════════════════════════╝{C.RESET}\n"
    )
    _emit(banner)

    # ── Parâmetros
    NUM_PROCESSES  = 3      # mínimo 2 conforme enunciado
    ACCESSES_EACH  = 25     # instruções por processo
    DELAY_BETWEEN  = 0.0   # segundos entre instruções 

    # Tamanhos de processo explícitos (entre 1 byte e 1 MB)
    PROCESS_SIZES = [
        512  * 1024,    # P1: 512 KB
        256  * 1024,    # P2: 256 KB
        768  * 1024,    # P3: 768 KB
    ]

    # ── Inicialização
    phys_mem = PhysicalMemory()
    mmu      = MMU(phys_mem)

    processes = []
    for i in range(NUM_PROCESSES):
        color = PROC_COLORS[i % len(PROC_COLORS)]
        p = LightweightProcess(
            name         = f"P{i+1}",
            mmu          = mmu,
            process_size = PROCESS_SIZES[i],
            num_accesses = ACCESSES_EACH,
            output_cb    = make_output_callback(color),
            seed         = i * 42 + 7,
            delay        = DELAY_BETWEEN,
        )
        processes.append(p)

    # ── Cabeçalho de colunas
    hdr = (f"{C.DIM}{'Processo':<12} │ "
           f"{'Instrução':<8}  {'Endereço Virtual':<20}"
           f"{'Resultado'}{C.RESET}")
    _emit(hdr)
    _emit(f"{C.DIM}{'─'*72}{C.RESET}", "─"*72)

    # ── Disparo das threads
    start = time.time()
    for p in processes:
        p.start()

    for p in processes:
        p.join()

    elapsed = time.time() - start
    _emit(f"\n{C.DIM}  Simulação concluída em {elapsed:.2f}s{C.RESET}",
          f"  Simulação concluída em {elapsed:.2f}s")

    # ── Relatório final + log
    print_report(mmu, processes)
    log_path = save_log()
    _emit(f"{C.GREEN}  ✔ Log salvo: {log_path}{C.RESET}",
          f"  Log salvo: {log_path}")


if __name__ == "__main__":
    main()
