"""
memory.py — Modelos de memória principal e virtual

Constantes do sistema fictício:
  Memória principal : 64 KB  →  8 frames de 8 KB
  Memória virtual   : 1 MB   → 128 páginas de 8 KB
"""

import random
import string

# ─── Constantes ───────────────────────────────────────────────────────────────
PAGE_SIZE       = 8 * 1024          # 8 KB em bytes
PHYSICAL_SIZE   = 64 * 1024         # 64 KB
VIRTUAL_SIZE    = 1 * 1024 * 1024   # 1 MB

NUM_FRAMES      = PHYSICAL_SIZE  // PAGE_SIZE   # 8
NUM_PAGES       = VIRTUAL_SIZE   // PAGE_SIZE   # 128


# ─── Memória Virtual ──────────────────────────────────────────────────────────
class VirtualMemory:
    """
    Representa o espaço de endereçamento virtual de 1 MB.
    Cada página de 8 KB contém dados simulados (bytes aleatórios + rótulo).
    Os dados são gerados de forma deterministítca por página para que o
    conteúdo seja sempre o mesmo quando uma página é carregada.
    """

    def __init__(self, owner: str):
        self.owner = owner
        self._page_data: dict[int, bytes] = {}

    def get_page_data(self, page_number: int) -> bytes:
        if page_number not in self._page_data:
            rng = random.Random(hash(self.owner) ^ page_number)
            label = f"[{self.owner}|PG{page_number:03d}]".encode().ljust(32)
            rest  = bytes(rng.randint(32, 126) for _ in range(PAGE_SIZE - 32))
            self._page_data[page_number] = label + rest
        return self._page_data[page_number]

    def read_byte(self, page_number: int, offset: int) -> int:
        return self.get_page_data(page_number)[offset]


# ─── Memória Principal ────────────────────────────────────────────────────────
class Frame:
    """Um frame de 8 KB na memória principal."""

    def __init__(self, frame_id: int):
        self.frame_id   = frame_id
        self.occupied   = False
        self.owner      = None          
        self.page_number = None         
        self.data: bytes | None = None
        self.ref_bit    = 0             

    def load(self, owner: str, page_number: int, data: bytes):
        self.occupied    = True
        self.owner       = owner
        self.page_number = page_number
        self.data        = data
        self.ref_bit     = 1

    def evict(self):
        evicted = (self.owner, self.page_number)
        self.occupied    = False
        self.owner       = None
        self.page_number = None
        self.data        = None
        self.ref_bit     = 0
        return evicted

    def read_byte(self, offset: int) -> int:
        return self.data[offset]

    def __repr__(self):
        if self.occupied:
            return (f"Frame({self.frame_id}: {self.owner}|PG{self.page_number:03d} "
                    f"ref={self.ref_bit})")
        return f"Frame({self.frame_id}: FREE)"


class PhysicalMemory:
    """
    Memória principal de 64 KB dividida em 8 frames de 8 KB.
    Expõe operações de alocação, leitura e estado.
    """

    def __init__(self):
        self.frames = [Frame(i) for i in range(NUM_FRAMES)]

    def find_free_frame(self) -> Frame | None:
        for f in self.frames:
            if not f.occupied:
                return f
        return None

    def has_free_frame(self) -> bool:
        return any(not f.occupied for f in self.frames)

    def get_frame(self, frame_id: int) -> Frame:
        return self.frames[frame_id]

    def snapshot(self) -> list[dict]:
        return [
            {
                "frame_id"   : f.frame_id,
                "occupied"   : f.occupied,
                "owner"      : f.owner,
                "page"       : f.page_number,
                "ref_bit"    : f.ref_bit,
            }
            for f in self.frames
        ]
