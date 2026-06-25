"""
mmu.py — Unidade de Gerenciamento de Memória (MMU)

Responsabilidades:
  • Manter a tabela de páginas de cada processo
  • Traduzir endereço virtual → endereço físico
  • Detectar e tratar page faults
  • Executar algoritmo de substituição Clock (Segunda Chance)

Algoritmo de substituição: Clock (Segunda Chance)
──────────────────────────────────────────────────
  Cada frame possui um bit de referência (ref_bit).
  Quando uma página é acessada, ref_bit = 1.
  Na substituição, um ponteiro circular percorre os frames:
    - ref_bit == 1 → zera o bit e avança (dá uma "segunda chance")
    - ref_bit == 0 → este frame é substituído
  Justificativa: aproximação eficiente do LRU sem custo de timestamps;
  é o algoritmo usado em variantes reais de SO (ex.: Linux). Diferente
  do FIFO (ignora recência) e do LRU (custo de rastreamento total),
  o Clock equilibra precisão e desempenho, fazendo sentido didático e prático.
"""

import threading
from memory import PhysicalMemory, VirtualMemory, Frame, NUM_PAGES, PAGE_SIZE


# ─── Entrada da Tabela de Páginas ─────────────────────────────────────────────
class PageTableEntry:
    def __init__(self):
        self.valid      = False   
        self.frame_id   = None    
        self.ref_bit    = 0      

    def __repr__(self):
        if self.valid:
            return f"PTE(valid, frame={self.frame_id})"
        return "PTE(invalid)"


# ─── MMU ──────────────────────────────────────────────────────────────────────
class MMU:
    """
    MMU global compartilhada por todos os processos leves.
    O lock garante acesso exclusivo durante traduções e page faults,
    evitando condições de corrida entre threads.
    """

    def __init__(self, physical_memory: PhysicalMemory):
        self.physical_memory = physical_memory
        self.lock = threading.Lock()
        self.page_tables: dict[str, list[PageTableEntry]] = {}
        self._clock_hand = 0
        self.stats = {
            "hits"         : 0,
            "page_faults"  : 0,
            "replacements" : 0,
        }

        self.event_log: list[dict] = []

    # ── Registro de processo ──────────────────────────────────────────────────
    def register_process(self, owner: str):
        with self.lock:
            if owner not in self.page_tables:
                self.page_tables[owner] = [PageTableEntry() for _ in range(NUM_PAGES)]

    # ── Tradução de endereço ──────────────────────────────────────────────────
    def translate(self, owner: str, virtual_address: int,
                  virtual_memory: VirtualMemory) -> dict:
        """
        Traduz um endereço virtual para físico.
        Retorna um dicionário com todos os detalhes do acesso para log/visualização.
        """
        with self.lock:
            page_number = virtual_address // PAGE_SIZE
            offset      = virtual_address %  PAGE_SIZE

            result = {
                "owner"              : owner,
                "virtual_address"    : virtual_address,
                "page_number"        : page_number,
                "offset"             : offset,
                "page_fault"         : False,
                "replaced_owner"     : None,
                "replaced_page"      : None,
                "frame_id"           : None,
                "physical_address"   : None,
                "byte_value"         : None,
                "page_content_label" : "",   
                "frame_snapshot"     : None,
            }

            pte = self.page_tables[owner][page_number]

            # ── HIT ──────────────────────────────────────────────────────────
            if pte.valid:
                frame = self.physical_memory.get_frame(pte.frame_id)
                frame.ref_bit = 1         
                pte.ref_bit   = 1

                physical_address = pte.frame_id * PAGE_SIZE + offset
                byte_value       = frame.read_byte(offset)

                content_label = frame.data[:32].decode("ascii", errors="replace").strip()

                self.stats["hits"] += 1
                result.update({
                    "frame_id"           : pte.frame_id,
                    "physical_address"   : physical_address,
                    "byte_value"         : byte_value,
                    "page_content_label" : content_label,
                    "frame_snapshot"     : self.physical_memory.snapshot(),
                })
                self._log(result)
                return result

            # ── PAGE FAULT ───────────────────────────────────────────────────
            result["page_fault"] = True
            self.stats["page_faults"] += 1

            page_data = virtual_memory.get_page_data(page_number)

            free_frame = self.physical_memory.find_free_frame()
            if free_frame is not None:
                free_frame.load(owner, page_number, page_data)
                pte.valid    = True
                pte.frame_id = free_frame.frame_id
                pte.ref_bit  = 1

                physical_address = free_frame.frame_id * PAGE_SIZE + offset
                byte_value       = free_frame.read_byte(offset)

                content_label = free_frame.data[:32].decode("ascii", errors="replace").strip()
                result.update({
                    "frame_id"           : free_frame.frame_id,
                    "physical_address"   : physical_address,
                    "byte_value"         : byte_value,
                    "page_content_label" : content_label,
                    "frame_snapshot"     : self.physical_memory.snapshot(),
                })
                self._log(result)
                return result

            victim_frame            = self._clock_replace()
            evicted_owner, evicted_pg = victim_frame.evict()

            if evicted_owner and evicted_owner in self.page_tables:
                self.page_tables[evicted_owner][evicted_pg].valid    = False
                self.page_tables[evicted_owner][evicted_pg].frame_id = None

            victim_frame.load(owner, page_number, page_data)
            pte.valid    = True
            pte.frame_id = victim_frame.frame_id
            pte.ref_bit  = 1

            self.stats["replacements"] += 1

            physical_address = victim_frame.frame_id * PAGE_SIZE + offset
            byte_value       = victim_frame.read_byte(offset)

            content_label = victim_frame.data[:32].decode("ascii", errors="replace").strip()
            result.update({
                "frame_id"           : victim_frame.frame_id,
                "physical_address"   : physical_address,
                "byte_value"         : byte_value,
                "page_content_label" : content_label,
                "replaced_owner"     : evicted_owner,
                "replaced_page"      : evicted_pg,
                "frame_snapshot"     : self.physical_memory.snapshot(),
            })
            self._log(result)
            return result

    # ── Algoritmo Clock (Segunda Chance) ──────────────────────────────────────
    def _clock_replace(self) -> Frame:
        """
        Percorre os frames em círculo.
        - ref_bit == 1 → zera e avança (segunda chance)
        - ref_bit == 0 → vítima escolhida
        Garante que, no pior caso, todos os bits são zerados e o
        ponteiro faz uma volta completa, escolhendo o primeiro frame.
        """
        frames    = self.physical_memory.frames
        num_frames = len(frames)

        for _ in range(num_frames * 2):
            frame = frames[self._clock_hand]
            self._clock_hand = (self._clock_hand + 1) % num_frames

            if frame.ref_bit == 0:
                return frame
            else:
                frame.ref_bit = 0
                if frame.owner and frame.owner in self.page_tables:
                    self.page_tables[frame.owner][frame.page_number].ref_bit = 0

        return frames[0]

    # ── Log de eventos ────────────────────────────────────────────────────────
    def _log(self, event: dict):
        self.event_log.append(event.copy())

    def get_stats(self) -> dict:
        with self.lock:
            return self.stats.copy()

    def get_page_table_summary(self, owner: str) -> list[dict]:
        with self.lock:
            if owner not in self.page_tables:
                return []
            return [
                {"page": i, "frame": e.frame_id, "ref": e.ref_bit}
                for i, e in enumerate(self.page_tables[owner])
                if e.valid
            ]
