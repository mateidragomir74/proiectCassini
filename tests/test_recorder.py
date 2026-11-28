from shadowaudit.ais.recorder import Recorder
from shadowaudit.ais.store import load_tracks, read_vessels
from shadowaudit.aoi import AREAS
from datetime import datetime, timedelta, timezone


def test_parses_positions_and_static(tmp_path):
    rec = Recorder(AREAS["varna"], tmp_path)
    rec.handle({"MessageType": "PositionReport", "MetaData": {"MMSI": 207123456},
                "Message": {"PositionReport": {"Latitude": 43.1, "Longitude": 28.2, "Sog": 9.5, "Cog": 120.0}}})
    rec.handle({"MessageType": "PositionReport", "MetaData": {"MMSI": 207123457},
                "Message": {"PositionReport": {"Latitude": 91.0, "Longitude": 181.0, "Sog": 102.3, "Cog": 360}}})
    rec.handle({"MessageType": "ShipStaticData", "MetaData": {"MMSI": 207123456},
                "Message": {"ShipStaticData": {"ImoNumber": 9074729, "Name": "TEST  ", "Type": 80,
                                               "Dimension": {"A": 120, "B": 30}}}})
    rec.flush()
    v = read_vessels(tmp_path)[207123456]
    assert (v.imo, v.name, v.ship_type, v.length_m) == ("9074729", "TEST", "tanker", 150.0)
    now = datetime.now(timezone.utc)
    tracks = load_tracks(tmp_path, now - timedelta(hours=1), now + timedelta(hours=1))
    assert list(tracks) == [207123456]          # the invalid position is dropped
    assert tracks[207123456].sog[0] == 9.5
