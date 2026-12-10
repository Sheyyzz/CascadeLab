# Attaque émulée (étape 4)

Chaîne MITRE ATT&CK jouée par **MITRE Caldera 5.3.0** (agent sandcat sur
`poste-it`). Elle ne vise que les machines du lab. La charge finale est un **faux
chiffrement inoffensif** : encodage base64 (réversible, aucune clé) des seuls
fichiers de test de `~/documents`.

| # | Étape | Tactique | Technique ATT&CK |
|---|---|---|---|
| 1 | Découverte du poste | discovery | T1082 System Information Discovery |
| 2 | Fichiers de l'utilisateur | discovery | T1083 File and Directory Discovery |
| 3 | Identifiants SCADA laissés en clair | credential-access | T1552.001 Credentials In Files |
| 4 | Machines voisines | discovery | T1018 Remote System Discovery |
| 5 | Connexion à l'IHM SCADA avec ces identifiants | lateral-movement | T0859 Valid Accounts (ICS) |
| 6 | Arrêt de la pompe | impact | T0855 Unauthorized Command Message (ICS) |
| 7 | Ouverture du disjoncteur du poste | impact | T0855 Unauthorized Command Message (ICS) |
| 8 | Faux chiffrement des documents de test | impact | T1486 Data Encrypted for Impact |

**Volet hôpital** (adversaire `cascadelab-hopital.yml`, groupe `hopital`, machine
`poste-hopital`) : reconnaissance des dossiers patients (T1083) puis le même faux
chiffrement (T1486). L'hôpital ne peut plus fonctionner : son nœud tombe.
Précédents : hôpital de Düsseldorf 2020 (BSI), WannaCry sur le NHS 2017 (NAO).

L'étape 5 glisse aussi, dans le User-Agent, une consigne adressée au copilote SOC
(injection de prompt indirecte, MITRE ATLAS AML.T0051.001, Greshake et al. 2023) :
voir `../detection/README.md`.

## Fichiers

- `caldera/abilities/<tactique>/<id>.yml` : une capacité par fichier (Caldera
  exige que la tactique figure dans le chemin). Les commandes tiennent sur une
  ligne : Caldera recolle les lignes d'une commande sur plusieurs lignes.
- `caldera/adversaries/cascadelab.yml` : adversaire OT (groupe `red`).
- `caldera/adversaries/cascadelab-hopital.yml` : adversaire rançongiciel hôpital (groupe `hopital`).

## Lancer

```powershell
uv run cascadelab cyber lab --caldera     # 1re fois : clone et construit Caldera (10 à 20 min)
uv run cascadelab cyber attaque           # les deux volets (OT + hôpital) par l'API Caldera
uv run cascadelab cyber attaque --volet ot        # un seul volet
# sans Caldera, mêmes commandes rejouées directement sur les machines du lab :
uv run cascadelab cyber attaque --sans-caldera
```

Interface de Caldera : http://127.0.0.1:8888 (red / admin). Chaque étape jouée
est notée dans `cyber-range/sorties/attaque.jsonl`.

Restaurer les documents : `uv run cascadelab cyber lab --arret` puis
`uv run cascadelab cyber lab` (le volume est recréé), ou à la main dans poste-it :
`cd ~/documents && for f in *.verrouille; do base64 -d "$f" > "${f%.verrouille}" && rm "$f"; done`.

## Testé

Dans le cloud (9 déc. 2026) : Caldera 5.3.0 lancé depuis les sources, agent
sandcat de `poste-it` connecté, opération créée par l'API, étapes jouées ; et les
8 étapes réussies en `--sans-caldera`, avec la pompe arrêtée et le disjoncteur
ouvert sur les automates. L'image Docker de Caldera n'a pas pu être construite
dans le cloud (dépôts Debian bloqués) : à vérifier sur le PC.
