# Détection (étape 4)

- **Wazuh** : journaux et intégrité des machines du lab
- **Suricata** : IDS réseau (règles Modbus incluses)
- **Zeek** : journaux réseau détaillés
- **Anomalies ML** : modèle entraîné sur le trafic normal du lab
- **Copilote SOC** : LLM local qui résume les alertes. Les journaux sont traités
  comme des données non fiables (test d'injection de prompt, Greshake 2023).

Les alertes sont écrites dans un volume lu par le bridge, qui déclenche la cascade.
