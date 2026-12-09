"""Source GTFS : arrêts de métro, de tram et de bus de la zone (fichier fictif)."""

import zipfile

from cascadelab.core.geo import Zone
from cascadelab.core.model import Layer
from cascadelab.pipeline.sources.base import SourceRequest
from cascadelab.pipeline.sources.gtfs import GtfsSource

ZONE = Zone("c", 46.52, 6.63, 1000)

FILES = {
    "stops.txt": """stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station
"P1","Flon","46.5205","6.6300","1",""
"P1:1","Flon","46.5204","6.6299","","P1"
"P1:2","Flon","46.5206","6.6301","","P1"
"B1","Place","46.5220","6.6320","",""
"T1","Tram","46.5180","6.6280","",""
"R1","Gare","46.5170","6.6290","",""
"LOIN","Genève","46.2100","6.1420","",""
""",
    "routes.txt": """route_id,agency_id,route_short_name,route_long_name,route_desc,route_type
"m","1","m1","","M","401"
"b","1","6","","B","700"
"t","1","T1","","T","900"
"s","2","S1","","S","106"
""",
    "trips.txt": """route_id,service_id,trip_id
"m","x","tm"
"b","x","tb"
"t","x","tt"
"s","x","ts"
""",
    "stop_times.txt": """trip_id,arrival_time,departure_time,stop_id,stop_sequence
"tm","05:00:00","05:00:00","P1:1","1"
"tb","05:00:00","05:00:00","P1:2","1"
"tb","05:05:00","05:05:00","B1","2"
"tb","05:10:00","05:10:00","LOIN","3"
"tt","05:00:00","05:00:00","T1","1"
"ts","05:00:00","05:00:00","R1","1"
""",
}


def test_arrets_de_la_zone(tmp_path):
    (tmp_path / "gtfs").mkdir()
    with zipfile.ZipFile(tmp_path / "gtfs" / "gtfs.zip", "w") as z:
        for name, text in FILES.items():
            z.writestr(name, "﻿" + text)
    req = SourceRequest({}, ZONE, (Layer.TRANSPORTS,), tmp_path / "raw", shared_dir=tmp_path)
    nodes = {n.id: n for n in GtfsSource().parse(req)}
    # quais regroupés sous la gare ; métro avant bus ; train et hors zone ignorés
    assert set(nodes) == {"gtfs/P1", "gtfs/B1", "gtfs/T1"}
    flon = nodes["gtfs/P1"]
    assert flon.kind == "metro_station" and flon.attrs["lignes"] == "6, m1"
    assert (flon.lon, flon.lat) == (6.63, 46.5205)  # position de la gare
    assert nodes["gtfs/B1"].kind == "bus_stop"
    assert nodes["gtfs/T1"].kind == "tram_stop"
    assert all(n.layer == Layer.TRANSPORTS and n.source == "gtfs" for n in nodes.values())


def test_fichier_absent(tmp_path):
    req = SourceRequest({}, ZONE, (Layer.TRANSPORTS,), tmp_path, shared_dir=tmp_path)
    assert list(GtfsSource().parse(req)) == []
