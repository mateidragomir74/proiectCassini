import numpy as np

from shadowaudit.ships import detect


def _scene(seed=0, shape=(400, 400)):
    rng = np.random.default_rng(seed)
    img = rng.gamma(shape=4.0, scale=0.25, size=shape).astype(np.float32)  # speckled sea, mean 1
    sea = np.ones(shape, dtype=bool)
    sea[:, :40] = False                     # a strip of land on the west
    shore = np.full(shape, 10_000.0)
    return img, sea, shore


def _lonlat(r, c):
    return c, r


def test_finds_a_ship_and_measures_it():
    img, sea, shore = _scene()
    img[200:202, 195:204] = 400.0           # 9 x 2 px bright hull, ~26 dB above clutter
    targets = detect(img, sea, shore, 20.0, _lonlat)
    assert len(targets) == 1
    t = targets[0]
    assert abs(t.row - 200.5) < 1 and abs(t.col - 199) < 1
    assert 100 <= t.length_m <= 250
    assert 60 <= t.heading_deg <= 120        # hull lies east-west


def test_quiet_sea_and_land_give_nothing():
    img, sea, shore = _scene(seed=1)
    img[100:104, 10:20] = 500.0              # bright building on land
    assert detect(img, sea, shore, 20.0, _lonlat) == []
