# Zeek du lab : journaux JSON (conn.log, http.log, modbus.log…) dans
# cyber-range/sorties/zeek/. Modbus est analysé d'office sur le port 502.
@load base/protocols/modbus
@load policy/protocols/modbus/track-memmap
redef LogAscii::use_json = T;
