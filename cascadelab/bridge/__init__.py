"""Pont cyber range → graphe (étape 4).

- `cibles` : lit les `cyber-range/lab/*/target.yaml` (machines du lab, nœuds du
  graphe par sélecteur, sources de détection) ;
- `attaque` : chaîne Caldera (ATT&CK), jouée par Caldera ou rejouée directement ;
- `alertes` : alertes Suricata, Wazuh et ML au même format, cibles compromises ;
- `pont` : cibles compromises → scénario (cause `attaque:<cible>`) → cascade.

Ajouter une cible au lab ne demande aucun changement ici.
"""
