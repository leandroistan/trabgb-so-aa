"""
process.py — Processo leve (thread) que gera instruções e acessa memória virtual

Cada processo leve:
  • Possui tamanho próprio em [1 byte, 1 MB]
  • Só acessa endereços dentro do seu próprio espaço de tamanho
  • Gera instruções (READ / WRITE / EXEC) que são enviadas à MMU
  • A instrução gerada é exibida na saída padrão
"""

import threading
import random
import time

from memory import VirtualMemory, VIRTUAL_SIZE
INSTRUCTION_TYPES = ["READ", "WRITE", "EXEC"]

class LightweightProcess(threading.Thread):
    """
    Processo leve (thread) com tamanho de processo em [1 byte, 1 MB].

    Parâmetros
    ----------
    name         : identificador do processo (ex.: "P1", "P2")
    mmu          : instância compartilhada da MMU
    process_size : tamanho do processo em bytes [1, 1 MB]; None = aleatório
    num_accesses : quantos acessos (instruções) o processo realiza
    output_cb    : callback(event_dict) para exibição thread-safe
    seed         : semente para reprodutibilidade
    delay        : pausa entre instruções 
    """

    def __init__(self, name: str, mmu, process_size: int = None,
                 num_accesses: int = 20, output_cb=None,
                 seed: int = None, delay: float = 0.05):
        super().__init__(name=name, daemon=True)
        self.proc_name    = name
        self.mmu          = mmu
        self.num_accesses = num_accesses
        self.output_cb    = output_cb or (lambda e: None)
        self.delay        = delay

        self._rng = random.Random(seed if seed is not None else hash(name))

        if process_size is not None:
            self.process_size = max(1, min(process_size, VIRTUAL_SIZE))
        else:
            self.process_size = self._rng.randint(1, VIRTUAL_SIZE)

        self.virtual_memory = VirtualMemory(owner=name)

        self.results: list[dict] = []

    def run(self):
        self.mmu.register_process(self.proc_name)

        for seq in range(1, self.num_accesses + 1):
            instr_type   = self._rng.choice(INSTRUCTION_TYPES)
            virtual_addr = self._rng.randint(0, self.process_size - 1)

            event = self.mmu.translate(
                owner           = self.proc_name,
                virtual_address = virtual_addr,
                virtual_memory  = self.virtual_memory,
            )
            event["seq"]          = seq
            event["instr_type"]   = instr_type
            event["process_size"] = self.process_size

            self.results.append(event)
            self.output_cb(event)

            time.sleep(self.delay)
