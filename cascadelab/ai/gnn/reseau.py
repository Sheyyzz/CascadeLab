"""Réseau de neurones sur graphe, écrit avec numpy seul (pas de PyTorch à installer).

Architecture reprise du banc d'essai PowerGraph (Varbella et al. 2024, § 4,
« Experimental Setting ») : plusieurs couches de passage de messages, chacune
suivie d'une activation PReLU, puis une couche linéaire qui donne une valeur par
site (tâche « au niveau des nœuds »).

Couche de passage de messages : GINEConv (Hu et al. 2020), telle que définie
dans PyTorch Geometric, la bibliothèque de PowerGraph. C'est une des 4
architectures de PowerGraph, la seule des 4 qui prend les attributs des liens
sans mécanisme d'attention. Version GIN-0 (ε = 0, valeur par défaut de PyTorch
Geometric ; Xu et al. 2019 montrent que GIN-0 fait aussi bien) :

    h'_v = MLP( h_v + Σ_{u → v} ReLU(h_u + e_uv · W_e) )
    MLP(z) = ReLU(z · W1 + b1) · W2 + b2

Les messages vont de la source u vers la cible v du lien de dépendance, comme
la panne (sens par défaut de PyTorch Geometric, `flow="source_to_target"`).

Sortie : p_v = σ(h_v^L · w + b), probabilité que le site v tombe.
Perte : entropie croisée binaire, moyenne sur les sites qui ne sont pas des
pannes de départ (Goodfellow, Bengio, Courville 2016, § 6.2.2.2).
Optimiseur : Adam (Kingma & Ba 2015), taux 10⁻³ (PowerGraph).
Initialisation : celle de `torch.nn.Linear` (U(−1/√n, 1/√n), n = entrées),
pour rester comparable à PowerGraph, codé avec PyTorch.

Les gradients sont calculés à la main (rétropropagation, Rumelhart, Hinton,
Williams 1986) et vérifiés par différences finies dans tests/test_gnn.py.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import sparse


@dataclass
class Graphe:
    """Structure fixe du graphe : liens u → v et leurs attributs."""

    n_sites: int
    src: np.ndarray  # (M,) indice de la source de chaque lien
    tgt: np.ndarray  # (M,) indice de la cible
    attrs: np.ndarray  # (M, A) attributs des liens

    def __post_init__(self) -> None:
        m, n = len(self.src), self.n_sites
        ones = np.ones(m)
        # G : récupère h_u pour chaque lien ; S : additionne les messages sur la cible
        self.G = sparse.csr_matrix((ones, (np.arange(m), self.src)), shape=(m, n))
        self.S = sparse.csr_matrix((ones, (self.tgt, np.arange(m))), shape=(n, m))


def _mul(mat: sparse.csr_matrix, x: np.ndarray) -> np.ndarray:
    """Produit creux appliqué à un tableau (lignes, lot, d)."""
    r, b, d = x.shape
    return np.asarray(mat @ x.reshape(r, b * d)).reshape(mat.shape[0], b, d)


def _lin(rng: np.random.Generator, n_in: int, n_out: int) -> tuple[np.ndarray, np.ndarray]:
    k = 1 / np.sqrt(n_in)
    return rng.uniform(-k, k, (n_in, n_out)), rng.uniform(-k, k, n_out)


class Reseau:
    """GINE à `couches` couches de largeur `neurones`, sortie sigmoïde par site."""

    def __init__(
        self, n_entrees: int, n_attrs: int, couches: int, neurones: int, graine: int = 0
    ) -> None:
        rng = np.random.default_rng(graine)
        self.config = {
            "n_entrees": n_entrees,
            "n_attrs": n_attrs,
            "couches": couches,
            "neurones": neurones,
        }
        self.p: dict[str, np.ndarray] = {}
        d_in = n_entrees
        for c in range(couches):
            self.p[f"We{c}"], _ = _lin(rng, n_attrs, d_in)  # projection des attributs de lien
            self.p[f"W1_{c}"], self.p[f"b1_{c}"] = _lin(rng, d_in, neurones)
            self.p[f"W2_{c}"], self.p[f"b2_{c}"] = _lin(rng, neurones, neurones)
            self.p[f"a{c}"] = np.array([0.25])  # PReLU, valeur initiale de He et al. (2015)
            d_in = neurones
        w, b = _lin(rng, d_in, 1)
        self.p["w"], self.p["b"] = w[:, 0], b

    # -- calcul -----------------------------------------------------------

    def forward(self, g: Graphe, x: np.ndarray) -> tuple[np.ndarray, list]:
        """x : (N, B, F) entrées par site et par scénario → logits (N, B)."""
        h, caches = x, []
        for c in range(self.config["couches"]):
            e = g.attrs @ self.p[f"We{c}"]  # (M, d)
            pre = _mul(g.G, h) + e[:, None, :]
            msg = np.maximum(pre, 0)
            z = h + _mul(g.S, msg)
            a = z @ self.p[f"W1_{c}"] + self.p[f"b1_{c}"]
            r = np.maximum(a, 0)
            o = r @ self.p[f"W2_{c}"] + self.p[f"b2_{c}"]
            alpha = self.p[f"a{c}"][0]
            h_new = np.where(o > 0, o, alpha * o)
            caches.append((h, pre, z, a, r, o))
            h = h_new
        logits = h @ self.p["w"] + self.p["b"][0]
        return logits, [*caches, h]

    def predire(self, g: Graphe, x: np.ndarray) -> np.ndarray:
        logits, _ = self.forward(g, x)
        return 1 / (1 + np.exp(-logits))

    def perte(
        self, g: Graphe, x: np.ndarray, y: np.ndarray, masque: np.ndarray
    ) -> tuple[float, dict[str, np.ndarray]]:
        """Entropie croisée binaire moyenne sur `masque` (N, B) et ses gradients."""
        logits, caches = self.forward(g, x)
        n = max(masque.sum(), 1)
        # forme stable : log(1 + e^z) − y·z
        l_tout = np.logaddexp(0, logits) - y * logits
        loss = float((l_tout * masque).sum() / n)
        dlog = (1 / (1 + np.exp(-logits)) - y) * masque / n  # (N, B)

        grads: dict[str, np.ndarray] = {}
        h = caches[-1]
        grads["w"] = np.einsum("nbd,nb->d", h, dlog)
        grads["b"] = np.array([dlog.sum()])
        dh = dlog[:, :, None] * self.p["w"][None, None, :]
        for c in reversed(range(self.config["couches"])):
            h_in, pre, z, a, r, o = caches[c]
            alpha = self.p[f"a{c}"][0]
            do = np.where(o > 0, dh, alpha * dh)
            grads[f"a{c}"] = np.array([(dh * np.where(o > 0, 0, o)).sum()])
            grads[f"W2_{c}"] = np.einsum("nbi,nbj->ij", r, do)
            grads[f"b2_{c}"] = do.sum(axis=(0, 1))
            da = (do @ self.p[f"W2_{c}"].T) * (a > 0)
            grads[f"W1_{c}"] = np.einsum("nbi,nbj->ij", z, da)
            grads[f"b1_{c}"] = da.sum(axis=(0, 1))
            dz = da @ self.p[f"W1_{c}"].T
            dpre = _mul(g.S.T.tocsr(), dz) * (pre > 0)
            grads[f"We{c}"] = g.attrs.T @ dpre.sum(axis=1)
            dh = dz + _mul(g.G.T.tocsr(), dpre)
        return loss, grads

    # -- fichier ----------------------------------------------------------

    def enregistrer(self, chemin: Path, meta: dict) -> None:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        np.savez(chemin.with_suffix(".npz"), **self.p)
        chemin.with_suffix(".json").write_text(
            json.dumps({**meta, "reseau": self.config}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )

    @classmethod
    def charger(cls, chemin: Path) -> tuple[Reseau, dict]:
        meta = json.loads(chemin.with_suffix(".json").read_text(encoding="utf-8"))
        net = cls(**meta["reseau"])
        with np.load(chemin.with_suffix(".npz")) as f:
            net.p = {k: f[k] for k in f.files}
        return net, meta


class Adam:
    """Adam (Kingma & Ba 2015, algorithme 1), β1 = 0,9, β2 = 0,999, ε = 10⁻⁸."""

    def __init__(self, params: dict[str, np.ndarray], taux: float = 1e-3) -> None:
        self.taux, self.t = taux, 0
        self.m = {k: np.zeros_like(v) for k, v in params.items()}
        self.v = {k: np.zeros_like(v) for k, v in params.items()}

    def pas(self, params: dict[str, np.ndarray], grads: dict[str, np.ndarray]) -> None:
        self.t += 1
        for k, g in grads.items():
            self.m[k] = 0.9 * self.m[k] + 0.1 * g
            self.v[k] = 0.999 * self.v[k] + 0.001 * g * g
            m_hat = self.m[k] / (1 - 0.9**self.t)
            v_hat = self.v[k] / (1 - 0.999**self.t)
            params[k] = params[k] - self.taux * m_hat / (np.sqrt(v_hat) + 1e-8)
