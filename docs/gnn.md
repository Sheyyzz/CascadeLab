# IA 1 · GNN rapide (étape 3)

Le GNN apprend à imiter le moteur Monte-Carlo : on lui donne les sites en panne
au départ, il répond en moins d'une milliseconde quels autres sites tombent. Le
Monte-Carlo reste la référence ; le GNN sert quand il faut répondre tout de
suite (carte, cyber range, beaucoup de scénarios à la suite).

Code : [`cascadelab/ai/gnn/`](../cascadelab/ai/gnn/) · réglages :
[`config/gnn.yaml`](../config/gnn.yaml) · tests : [`tests/test_gnn.py`](../tests/test_gnn.py).

## Commandes (PowerShell)

```powershell
cd "D:\HP\Documents\CascadeLab Project\CascadeLab"
uv run cascadelab gnn entrainer                       # graphe de la zone active
uv run cascadelab gnn etat                            # mesures du dernier entraînement
uv run cascadelab simulate scenarios\exemple-panne-poste.yaml --model gnn
uv run cascadelab map                                 # onglet Scénario → « 4 · Moteur » → GNN
```

Essai sans données réelles : `uv run cascadelab gnn entrainer --fictif`
(ville tirée au hasard, rien de réel).

Entraînement plus court (une seule taille de réseau au lieu de la grille de 9) :
`uv run cascadelab gnn entrainer --couches 2 --neurones 16`. Sur la ville
fictive (235 sites), la grille complète prend environ 6 minutes ; le temps
augmente à peu près avec le nombre de sites.

Le modèle est écrit dans `data/processed/<ville>/<zone>/gnn/modele.npz` (poids)
et `modele.json` (réglages, mesures, version des données). Si le graphe change
(nouveau `fetch` ou nouveaux liens), le GNN refuse de prédire et demande un
nouvel entraînement.

Pas de PyTorch à installer : le réseau est écrit avec numpy (et scipy pour les
matrices creuses, déjà installé avec scikit-learn).

## Ce que disent les articles

| Article | Ce qu'on en reprend |
| --- | --- |
| Varbella, Gjorgiev, Sansavini (2023). *Geometric deep learning for online prediction of cascading failures in power grids.* RESS 237:109341. https://doi.org/10.1016/j.ress.2023.109341 | L'idée : générer des pannes avec un modèle de cascade, entraîner un GNN dessus, prédire « en ligne ». Résumé : « accuracy and balanced accuracy above 96 % » sur des jeux de test. Le texte complet n'a pas pu être lu ici (éditeur payant) ; le lien arXiv du plan (2303.13228) mène à un autre article. |
| Varbella, Amara, Gjorgiev, El-Assady, Sansavini (2024). *PowerGraph: a power grid benchmark dataset for graph neural networks.* NeurIPS 2024 Datasets and Benchmarks. https://arxiv.org/abs/2402.02827 | Les réglages exacts, § 4 « Experimental Setting » : couches de passage de messages suivies chacune d'une PReLU ; grille 1, 2, 3 couches × 8, 16, 32 neurones ; Adam, taux 10⁻³, 50 époques, taux réduit quand la validation stagne ; découpage 85 / 5 / 10 % ; lots de 32 pour les tâches au niveau des nœuds ; exactitude équilibrée comme mesure à cause du déséquilibre des classes. Annexe A.3 : pannes « single or multiple », tirées par Monte-Carlo, chaque scénario simulé = un exemple. |
| Hu et al. (2020). *Strategies for pre-training graph neural networks.* ICLR. | La couche GINE, une des 4 architectures testées dans PowerGraph (avec GCN, GAT, Transformer). |
| Xu, Hu, Leskovec, Jegelka (2019). *How powerful are graph neural networks?* ICLR. | GIN-0 (ε = 0) fait aussi bien que ε appris. |
| Kingma, Ba (2015). *Adam.* ICLR. | L'optimiseur, algorithme 1 (β₁ = 0,9, β₂ = 0,999, ε = 10⁻⁸). |
| He et al. (2015). *Delving deep into rectifiers.* ICCV. | PReLU, valeur initiale a = 0,25. |
| Brodersen et al. (2010). *The balanced accuracy and its posterior distribution.* ICPR. | Exactitude équilibrée = (taux de vrais positifs + taux de vrais négatifs) / 2. |
| Lin, Goyal, Girshick, He, Dollár (2017). *Focal loss for dense object detection.* ICCV, § 4.1. | Biais de sortie initialisé à log(π / (1 − π)), π = part de la classe rare. |

## Le modèle

Entrées d'un site v : x_v = [1 si v est une panne de départ, couche (un-parmi-7),
type de site (un-parmi-n)]. Attributs d'un lien u → v : e_uv = [p_uv, 1/n, θ/n],
où n est le nombre de sources du groupe redondant du lien et θ = `min_sources`
(n = θ = 1 pour un lien seul). Ce sont les paramètres du moteur, rien d'ajouté.

Couche ℓ (GINE, ε = 0) :

    m_v   = Σ_{u → v} ReLU(h_u + e_uv · W_e)
    h'_v  = PReLU( ReLU((h_v + m_v) · W₁ + b₁) · W₂ + b₂ )

Les messages suivent le sens des liens, de la source vers la cible, comme la
panne. Sortie : p̂_v = σ(h_v^L · w + b).

Perte : entropie croisée binaire, moyenne sur les sites qui ne sont pas des
pannes de départ (elles sont en panne par définition, le GNN les met à 1).

Prédiction : le GNN est un classifieur, comme dans PowerGraph. Un site compte en
panne si p̂_v ≥ 0,5 ; sa probabilité affichée est alors p̂_v, sinon 0.

## Les données d'entraînement

1. Toutes les pannes simples (N-1) des sites qui ont au moins un lien sortant
   (un site sans lien sortant ne fait tomber que lui-même).
2. `n_paires` paires de pannes (N-2) tirées au hasard parmi ces sites
   (1 000 par défaut, `config/gnn.yaml`). PowerGraph laisse ce nombre libre
   (« we define the size of the outage list ») : c'est un budget de calcul.
3. Étiquettes : probabilité de panne de chaque site, par le Monte-Carlo du projet
   (`engine/monte_carlo.py`). Quand tous les liens ont p = 1 (cas actuel), la
   cascade est déterministe et un seul tirage donne le résultat exact.

Le réseau gardé est celui de meilleure exactitude équilibrée en validation (à
égalité : plus petite perte de validation). Les mesures finales sont calculées
sur les 10 % de scénarios de test, jamais vus pendant l'entraînement.

## Résultat sur la ville fictive (vérification, 10 déc. 2026)

`cascadelab gnn entrainer --fictif` : 235 sites, 237 liens, 1 046 scénarios
(46 N-1, 1 000 N-2), grille complète.

| | Exactitude équilibrée (test) | Exactitude | Erreur absolue moyenne | Temps par scénario |
| --- | --- | --- | --- | --- |
| GNN 3 couches × 32 | 100 % | 100 % | 0,000 | 0,6 ms |
| Monte-Carlo, 1 000 tirages | référence | | | 28,5 ms |

La ville fictive est simple (cascade de 3 niveaux au plus) : ce résultat montre
que le code apprend, pas ce qu'il vaudra sur Lausanne. À refaire sur le PC avec
les vraies données ; `cascadelab gnn etat` affiche les mesures.

## Limites

- Le GNN ne voit qu'à L sauts (L = nombre de couches, 3 au plus dans la grille
  de PowerGraph). Une cascade plus longue que 3 liens peut être manquée : les
  mesures de test le montrent si c'est le cas.
- Pas d'événement local, pas d'instant de panne, pas de remise en service, pas
  d'intervalle de confiance, pas de chemin de risque : le Monte-Carlo s'en charge.
- Entraîné pour un graphe donné (mêmes sites, mêmes liens) et pour l'état
  « normal » seulement.
