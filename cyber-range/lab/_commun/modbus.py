"""Modbus/TCP minimal, bibliothèque standard seulement.

Juste ce qu'il faut au lab : lire des bobines (fonction 1), lire des registres
(fonction 3), écrire une bobine (fonction 5), écrire un registre (fonction 6).
Trames d'après la spécification officielle :
- Modbus Application Protocol Specification V1.1b3 (2012), § 6.1, 6.3, 6.5, 6.6 ;
- Modbus Messaging on TCP/IP Implementation Guide V1.0b (2006), § 3.1.3 (en-tête MBAP).
Toute autre fonction reçoit l'exception 01 (fonction non prise en charge).
"""

from __future__ import annotations

import asyncio
import socket
import struct

MBAP = struct.Struct(">HHHB")  # transaction, protocole (0), longueur, unité


class Memoire:
    """Bobines et registres d'un automate (adresses à partir de 0)."""

    def __init__(self, bobines: int = 8, registres: int = 8) -> None:
        self.bobines = [False] * bobines
        self.registres = [0] * registres


def _reponse(mem: Memoire, pdu: bytes) -> bytes:
    fc = pdu[0]
    try:
        if fc in (1, 3):
            adr, n = struct.unpack(">HH", pdu[1:5])
            if fc == 1:
                bits = mem.bobines[adr : adr + n]
                if len(bits) != n:
                    raise IndexError
                octets = bytearray((n + 7) // 8)
                for i, b in enumerate(bits):
                    octets[i // 8] |= int(b) << (i % 8)
                return bytes([fc, len(octets)]) + bytes(octets)
            regs = mem.registres[adr : adr + n]
            if len(regs) != n:
                raise IndexError
            return bytes([fc, 2 * n]) + struct.pack(f">{n}H", *regs)
        if fc == 5:
            adr, val = struct.unpack(">HH", pdu[1:5])
            mem.bobines[adr] = val == 0xFF00
            return pdu[:5]
        if fc == 6:
            adr, val = struct.unpack(">HH", pdu[1:5])
            mem.registres[adr] = val
            return pdu[:5]
        return bytes([fc | 0x80, 0x01])  # fonction non prise en charge
    except (IndexError, struct.error):
        return bytes([fc | 0x80, 0x02])  # adresse invalide


async def servir(mem: Memoire, port: int = 502) -> None:
    async def client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                tete = await reader.readexactly(MBAP.size)
                tid, _, longueur, unite = MBAP.unpack(tete)
                pdu = await reader.readexactly(longueur - 1)
                rep = _reponse(mem, pdu)
                writer.write(MBAP.pack(tid, 0, len(rep) + 1, unite) + rep)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    serveur = await asyncio.start_server(client, "0.0.0.0", port)
    async with serveur:
        await serveur.serve_forever()


def requete(hote: str, pdu: bytes, port: int = 502, timeout: float = 3.0) -> bytes:
    """Envoie une requête (une connexion par requête) et renvoie le PDU de réponse."""
    with socket.create_connection((hote, port), timeout=timeout) as s:
        s.sendall(MBAP.pack(1, 0, len(pdu) + 1, 1) + pdu)
        tete = s.recv(MBAP.size, socket.MSG_WAITALL)
        _, _, longueur, _ = MBAP.unpack(tete)
        rep = s.recv(longueur - 1, socket.MSG_WAITALL)
    if rep[0] & 0x80:
        raise OSError(f"exception Modbus {rep[1]} (fonction {rep[0] & 0x7F})")
    return rep


def lire_bobines(hote: str, adr: int, n: int, port: int = 502) -> list[bool]:
    rep = requete(hote, struct.pack(">BHH", 1, adr, n), port)
    return [bool(rep[2 + i // 8] >> (i % 8) & 1) for i in range(n)]


def lire_registres(hote: str, adr: int, n: int, port: int = 502) -> list[int]:
    rep = requete(hote, struct.pack(">BHH", 3, adr, n), port)
    return list(struct.unpack(f">{n}H", rep[2 : 2 + 2 * n]))


def ecrire_bobine(hote: str, adr: int, valeur: bool, port: int = 502) -> None:
    requete(hote, struct.pack(">BHH", 5, adr, 0xFF00 if valeur else 0), port)
