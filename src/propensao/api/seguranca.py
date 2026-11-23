"""Autenticação por chave de API e limite de requisições.

A chave nunca fica guardada: o servidor conhece só o SHA-256 dela, vindo de
variável de ambiente. A comparação é em tempo constante (`hmac.compare_digest`)
para o tempo de resposta não revelar quantos caracteres batem.

O limite é por chave, em janela deslizante de 60 segundos. Em produção com
várias réplicas ele iria para um armazenamento compartilhado (Redis); aqui,
com uma réplica, a memória basta e o comportamento é o mesmo.
"""

from __future__ import annotations

import hashlib
import hmac
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterable


def hash_da_chave(chave: str) -> str:
    return hashlib.sha256(chave.encode("utf-8")).hexdigest()


class Autenticador:
    def __init__(self, hashes_permitidos: Iterable[str]) -> None:
        self._hashes = tuple(h.strip().lower() for h in hashes_permitidos if h.strip())
        if not self._hashes:
            # Falha fechada: sem chave configurada, a API não sobe. Subir
            # aberta "só para testar" é como API vaza em produção.
            raise ValueError("nenhuma chave de API configurada")

    def identificar(self, chave: str | None) -> str | None:
        """Devolve o hash da chave se ela for válida, e None se não for."""
        if not chave:
            return None
        recebido = hash_da_chave(chave)
        valida = False
        for permitido in self._hashes:
            valida |= hmac.compare_digest(recebido, permitido)
        return recebido if valida else None


class LimiteDeRequisicoes:
    def __init__(self, por_minuto: int, relogio: Callable[[], float] = time.monotonic) -> None:
        if por_minuto < 1:
            raise ValueError("o limite precisa ser positivo")
        self._por_minuto = por_minuto
        self._relogio = relogio
        self._chamadas: dict[str, deque[float]] = defaultdict(deque)
        self._trava = threading.Lock()

    def permitir(self, identidade: str) -> bool:
        agora = self._relogio()
        with self._trava:
            fila = self._chamadas[identidade]
            while fila and agora - fila[0] >= 60:
                fila.popleft()
            if len(fila) >= self._por_minuto:
                return False
            fila.append(agora)
            return True
