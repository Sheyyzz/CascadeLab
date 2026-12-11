# Lectures par module

Les deux préprints arXiv n'ont pas été relus par des pairs : à utiliser comme
tendances, pas comme preuves.

| Module | Référence | Ce qu'on en tire |
|---|---|---|
| Graphe | Rinaldi, Peerenboom, Kelly (2001). *Identifying, understanding, and analyzing critical infrastructure interdependencies.* IEEE Control Systems Magazine 21(6):11–25. https://doi.org/10.1109/37.969131 | Les 4 types de dépendances pour typer les arêtes |
| Moteur | Stergiopoulos et al. (2016). *Time-based critical infrastructure dependency analysis for large-scale and cross-sectoral failures.* IJCIP 12:46–60. https://doi.org/10.1016/j.ijcip.2015.12.002 | Propagation avec probabilités et délais |
| Moteur | Mühlhofer et al. (2023). *A generalized natural hazard risk modelling framework for infrastructure failure cascades.* RESS 234:109194. https://www.sciencedirect.com/science/article/pii/S0951832023001096 | Cadre général de cascades ; règles de liens (k plus proches dans un rayon, seuil θ de redondance) reprises dans `cascadelab liens`, voir [liens-automatiques.md](liens-automatiques.md). Code de référence : module `networks` de CLIMADA Petals |
| IA 1 · GNN | Varbella, Gjorgiev, Sansavini (2023). *Geometric deep learning for online prediction of cascading failures in power grids.* RESS 237:109341. https://doi.org/10.1016/j.ress.2023.109341 (l'arXiv 2303.13228 cité dans le plan est un autre article : Nellikkath et Chatzivasileiadis, DTU) | Un GNN entraîné sur des simulations prédit les cascades en ligne |
| IA 1 · GNN | Varbella et al. (2024). *PowerGraph: a power grid benchmark dataset for graph neural networks.* NeurIPS 2024 D&B. https://arxiv.org/abs/2402.02827 | Réglages du GNN du projet (§ 4), voir docs/gnn.md. Données et benchmark pour tester le GNN |
| Jumeau numérique | PRECINCT (2024). *Protecting critical infrastructure against cascading effects.* Resilient Cities and Structures. https://doi.org/10.1016/j.rcns.2024.04.001 · https://gitlab.com/precinct-public | Projet UE le plus proche, Knowledge Graph API (Neo4j) |
| Cyber-physique | Cassottana et al. (2023). *Resilience analysis of cyber-physical systems: a review of models and methods.* Risk Analysis 43(11):2359–2379. https://doi.org/10.1111/risa.14089 | Revue des modèles de résilience cyber-physique |
| Copilote SOC | Deason et al. (2025). *CyberSOCEval.* Préprint. https://arxiv.org/abs/2509.20166 | Évaluer un LLM sur MITRE ATT&CK |
| Sécurité du LLM | Greshake et al. (2023). *Not what you've signed up for.* AISec@CCS 2023. https://arxiv.org/abs/2302.12173 | Test d'injection de prompt cachée dans les logs |
| Exercices + LLM | Härer (2026). *Model-Based Authoring of SOC Simulation Exercises for Cybersecurity Education.* Préprint. https://arxiv.org/abs/2611.14227 | Un LLM contraint par un modèle formel |
| IA 2 · briefing | JESIP. *Joint Doctrine: the interoperability framework*, modèle M/ETHANE. https://www.jesip.org.uk/methane | Rubriques de la note de crise (ETHANE), voir [briefing.md](briefing.md) |
| IA 2 · briefing | Nan et al. (2021). *Entity-level Factual Consistency of Abstractive Text Summarization.* EACL 2021, 2727–2733. https://aclanthology.org/2021.eacl-main.235 | Precision-source : chaque chiffre du résumé doit venir des faits |
| IA 2 · briefing | Hines et al. (2024). *Defending Against Indirect Prompt Injection Attacks With Spotlighting.* Préprint. https://arxiv.org/abs/2403.14720 | Faits délimités, traités comme données (aussi pour le copilote SOC) |
