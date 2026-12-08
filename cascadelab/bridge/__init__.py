"""Pont cyber range → graphe (étape 4).

Lit les `target.yaml` de `cyber-range/lab/*/` : chaque cible du lab dit à quels
types de nœuds du graphe elle correspond. Quand la détection (Wazuh, Suricata,
Zeek) signale une machine compromise, le bridge crée un `core.Scenario` avec la
cause `attaque:<cible>` et lance la cascade. Ajouter une cible au lab ne demande
aucun changement ici.
"""
