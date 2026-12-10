# Cyber range isolé (étape 4)

Lab Docker où une attaque émulée compromet des machines, est détectée, puis
déclenche la cascade dans le graphe de la ville. **Tout reste dans le lab** :
aucun scan ni test sur les vrais systèmes de la ville ou de ses opérateurs
(voir [SECURITY.md](../SECURITY.md)).

| Dossier | Rôle |
|---|---|
| [`lab/`](lab/README.md) | Les cibles (IT communal, station de pompage, poste électrique, hôpital), une par sous-dossier |
| [`attack/`](attack/README.md) | MITRE Caldera : volet OT (8 étapes ATT&CK) et volet hôpital (rançongiciel), faux chiffrement inoffensif |
| [`detection/`](detection/README.md) | Suricata, Zeek, Wazuh, anomalies ML, copilote SOC, test d'injection de prompt |
| `docker-compose.yml` | Réseaux internes `it` et `ot`, séparés du compose principal |
| `sorties/` | Ce que produit le lab (non versionné), lu par le bridge |

```
poste-it ──HTTP──▶ scada (IHM) ──Modbus──▶ plc-pompage, rtu-poste
   réseau it          │   réseau ot
poste-hopital         └─ Suricata + Zeek (pile réseau du SCADA)
   réseau it (rançongiciel)
Wazuh : documents de poste-it et de poste-hopital + journal de l'IHM
```

Commandes (`cascadelab cyber …`) : `lab`, `etat`, `attaque`, `alertes`, `ml`,
`copilote`, `pont [--suivre]`, `demo`. Le lien avec le graphe est fait par
[`cascadelab/bridge`](../cascadelab/bridge/__init__.py). Démo pas à pas :
[docs/demo-etape4.md](../docs/demo-etape4.md).
