"""
Lecture de la mémoire et des processus du Mac, par ctypes (libSystem) et psutil.

- Pression mémoire : sysctl kern.memorystatus_vm_pressure_level (1, 2, 4) et
  kern.memorystatus_level (part libre, celle de la commande memory_pressure).
- Swap : sysctl vm.swapusage (struct xsw_usage). RAM installée : hw.memsize.
- Empreinte de chaque processus : proc_pid_rusage (phys_footprint, la colonne Mémoire
  du Moniteur d'activité), chemin par proc_pidpath, appli responsable par
  responsibility_get_pid_responsible_for_pid (privée mais exportée ; repli sur le
  chemin du processus si elle manque).

Les processus d'autres utilisateurs (root, _windowserver) refusent proc_pid_rusage :
ils sont ignorés, ce qui convient puisque RamWatch ne propose que les applis de l'utilisateur.
Les fonctions de décodage (swap, temps) sont pures et testées partout.
"""

import ctypes
import ctypes.util
import struct
import sys

import psutil

from .groupes import Processus
from .niveaux import PRESSION_NORMALE, EtatMemoire

RUSAGE_INFO_V2 = 2
TAILLE_CHEMIN = 4096  # PROC_PIDPATHINFO_MAXSIZE
FORMAT_XSW_USAGE = "=QQQIi"  # total, disponible, utilisé, taille de page, chiffré


class _RusageInfoV2(ctypes.Structure):
    """struct rusage_info_v2 de <sys/resource.h>, dans l'ordre exact des champs."""

    _fields_ = [("ri_uuid", ctypes.c_uint8 * 16)] + [(nom, ctypes.c_uint64) for nom in (
        "ri_user_time", "ri_system_time", "ri_pkg_idle_wkups", "ri_interrupt_wkups", "ri_pageins",
        "ri_wired_size", "ri_resident_size", "ri_phys_footprint", "ri_proc_start_abstime",
        "ri_proc_exit_abstime", "ri_child_user_time", "ri_child_system_time", "ri_child_pkg_idle_wkups",
        "ri_child_interrupt_wkups", "ri_child_pageins", "ri_child_elapsed_abstime",
        "ri_diskio_bytesread", "ri_diskio_byteswritten")]


class _MachTimebase(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


# --- Décodage (pur) -----------------------------------------------------------------


def decoder_swap(brut: bytes) -> tuple[int, int]:
    """(total, utilisé) en octets depuis le contenu de vm.swapusage."""
    total, _disponible, utilise, _page, _chiffre = struct.unpack(FORMAT_XSW_USAGE, brut[: struct.calcsize(FORMAT_XSW_USAGE)])
    return total, utilise


def unites_mach_en_secondes(valeur: int, numer: int, denom: int) -> float:
    """Les temps de rusage sont en unités mach : 1 ns sur Intel, 125/3 ns sur puce Apple."""
    return valeur * numer / denom / 1e9

# --- Accès au système (macOS seulement) --------------------------------------------


class _LibSystem:
    """Fonctions de libSystem, chargées une fois."""

    def __init__(self) -> None:
        if sys.platform != "darwin":
            raise OSError("RamWatch pour Mac ne lit la mémoire que sous macOS")
        self.lib = ctypes.CDLL(ctypes.util.find_library("System") or "/usr/lib/libSystem.B.dylib", use_errno=True)
        self.lib.sysctlbyname.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
                                          ctypes.c_void_p, ctypes.c_size_t]
        self.lib.proc_pidpath.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        self.lib.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(_RusageInfoV2)]
        self.responsable = getattr(self.lib, "responsibility_get_pid_responsible_for_pid", None)
        if self.responsable is not None:
            self.responsable.argtypes = [ctypes.c_int]
            self.responsable.restype = ctypes.c_int
        base = _MachTimebase()
        self.lib.mach_timebase_info(ctypes.byref(base))
        self.numer, self.denom = base.numer, base.denom

    def sysctl(self, nom: str, taille: int) -> bytes:
        """Valeur brute d'un sysctl. Lève OSError si macOS refuse ou ne le connaît pas."""
        tampon = ctypes.create_string_buffer(taille)
        longueur = ctypes.c_size_t(taille)
        if self.lib.sysctlbyname(nom.encode(), tampon, ctypes.byref(longueur), None, 0) != 0:
            erreur = ctypes.get_errno()
            raise OSError(erreur, f"sysctl {nom} : erreur {erreur}")
        return tampon.raw[: longueur.value]

    def entier(self, nom: str) -> int:
        brut = self.sysctl(nom, 8)
        return int.from_bytes(brut, sys.byteorder)

    def chemin(self, pid: int) -> str:
        tampon = ctypes.create_string_buffer(TAILLE_CHEMIN)
        n = self.lib.proc_pidpath(pid, tampon, TAILLE_CHEMIN)
        return tampon.raw[:n].decode("utf-8", "replace") if n > 0 else ""

    def rusage(self, pid: int) -> _RusageInfoV2 | None:
        info = _RusageInfoV2()
        if self.lib.proc_pid_rusage(pid, RUSAGE_INFO_V2, ctypes.byref(info)) != 0:
            return None  # processus disparu ou d'un autre utilisateur
        return info

    def pid_responsable(self, pid: int) -> int:
        if self.responsable is None:
            return pid
        r = self.responsable(pid)
        return r if r > 0 else pid


_lib: _LibSystem | None = None


def _libsystem() -> _LibSystem:
    global _lib
    if _lib is None:
        _lib = _LibSystem()
    return _lib


def lire_etat() -> EtatMemoire:
    """Relevé de la mémoire du Mac. Lève OSError si macOS refuse un des sysctl."""
    lib = _libsystem()
    swap_total, swap_utilise = decoder_swap(lib.sysctl("vm.swapusage", struct.calcsize(FORMAT_XSW_USAGE)))
    return EtatMemoire(
        pression_noyau=lib.entier("kern.memorystatus_vm_pressure_level") or PRESSION_NORMALE,
        libre_pourcent=lib.entier("kern.memorystatus_level"),
        swap_utilise_octets=swap_utilise,
        swap_total_octets=swap_total,
        ram_installee_octets=lib.entier("hw.memsize"),
    )


class LecteurProcessus:
    """Lit les processus de l'utilisateur. Les chemins sont gardés en cache : ils ne changent
    pas pendant la vie d'un processus, et les relire toutes les 5 s coûterait pour rien."""

    def __init__(self) -> None:
        self._chemins: dict[tuple[int, int], str] = {}

    def lire(self) -> list[Processus]:
        lib = _libsystem()
        lus = []
        chemin_de: dict[int, str] = {}
        vus: dict[tuple[int, int], str] = {}
        for pid in psutil.pids():
            info = lib.rusage(pid) if pid > 0 else None
            if info is None:
                continue
            # (pid, date de départ) : un numéro réutilisé par un nouveau processus ne garde pas l'ancien chemin.
            cle = (pid, info.ri_proc_start_abstime)
            chemin = self._chemins.get(cle) or lib.chemin(pid)
            vus[cle] = chemin_de[pid] = chemin
            lus.append((pid, info, chemin))
        self._chemins = vus

        processus = []
        for pid, info, chemin in lus:
            responsable = lib.pid_responsable(pid)
            chemin_resp = chemin if responsable == pid else (chemin_de.get(responsable) or lib.chemin(responsable) or chemin)
            temps = unites_mach_en_secondes(info.ri_user_time + info.ri_system_time, lib.numer, lib.denom)
            processus.append(Processus(pid, chemin, chemin_resp, info.ri_phys_footprint, temps))
        return processus


class ProcesseurTotal:
    """Occupation totale du processeur, en %, entre deux relevés et en moyenne par minute."""

    NB_POINTS = 120  # 10 min de courbe à un relevé toutes les 5 s (page Processeur)

    def __init__(self) -> None:
        self._avant = psutil.cpu_times()
        self._debut_minute = self._avant
        self.total = 0
        self.recents: list[int] = []  # du plus ancien au plus récent

    @staticmethod
    def _pourcent(debut, fin) -> int:
        occupe = (fin.user - debut.user) + (fin.system - debut.system) + (fin.nice - debut.nice)
        ecoule = occupe + (fin.idle - debut.idle)
        return max(0, min(100, round(100 * occupe / ecoule))) if ecoule > 0 else -1

    def relever(self) -> int:
        maintenant = psutil.cpu_times()
        self.total = max(0, self._pourcent(self._avant, maintenant))
        self._avant = maintenant
        self.recents.append(self.total)
        del self.recents[: -self.NB_POINTS]
        return self.total

    def moyenne_depuis_dernier_appel(self) -> int:
        """Moyenne depuis l'appel précédent (une fois par minute, pour l'historique) ;
        -1 tant qu'il n'y a rien de mesuré : on n'écrit pas un 0 % qui n'a pas été mesuré."""
        moyenne = self._pourcent(self._debut_minute, self._avant)
        self._debut_minute = self._avant
        return moyenne


# --- Mode efficacité : arrière-plan de macOS --------------------------------------------

PRIO_DARWIN_PROCESS = 4     # <sys/resource.h> : la cible est un processus entier
PRIO_DARWIN_BG = 0x1000     # arrière-plan : processeur, disque et réseau en dernier
PRIO_DARWIN_NORMAL = 0


def _setpriority(pid: int, valeur: int) -> bool:
    libc = ctypes.CDLL(None, use_errno=True)
    return libc.setpriority(PRIO_DARWIN_PROCESS, pid, valeur) == 0


def mettre_en_arriere_plan(pid: int) -> bool:
    """Pendant Mac de l'EcoQoS de Windows (même mécanisme que « taskpolicy -b »).
    Faux si macOS refuse (processus d'un autre utilisateur, disparu)."""
    return _setpriority(pid, PRIO_DARWIN_BG)


def rendre_vitesse(pid: int) -> None:
    _setpriority(pid, PRIO_DARWIN_NORMAL)


def priorite_darwin(pid: int) -> int:
    """Valeur brute de getpriority(PRIO_DARWIN_PROCESS) : 0 au premier plan (-1 : erreur)."""
    libc = ctypes.CDLL(None, use_errno=True)
    return libc.getpriority(PRIO_DARWIN_PROCESS, pid)


def est_en_arriere_plan(pid: int) -> bool:
    """Sert aux tests sur un vrai Mac. Selon la version du noyau, la valeur lue est 1 ou
    PRIO_DARWIN_BG elle-même : tout nombre positif veut dire « en arrière-plan »."""
    return priorite_darwin(pid) > 0


def date_creation(pid: int) -> int:
    """Date de création en centièmes de seconde (0 si disparu) : écarte un pid réutilisé."""
    try:
        return int(psutil.Process(pid).create_time() * 100)
    except psutil.Error:
        return 0
