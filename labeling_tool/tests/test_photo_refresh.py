"""After an upload: the job's photo list is fetched again in the background
and the local photo numbers and surface fields follow the server."""
from PyQt5.QtWidgets import QApplication

from labeling_tool.session import photo_edits as E
from labeling_tool.session.manifest import Manifest, PhotoEntry

_app = QApplication.instance() or QApplication([])


def _manifest(*nums):
    m = Manifest(session_id=45, base="")
    for n in nums:
        m.add(PhotoEntry(filename=f"stitched_{n}.jpg", timestamp=n, photo_id=n,
                         report_photo_num=n, px_per_cm=2.0))
    return m


# ---------------------------------------------------------------- apply_photo_refresh
def test_new_photo_numbers_are_written():
    m = _manifest(1, 3)
    changed = E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 1},
                                        {"timestamp": 3, "reportPhotoNum": 2}])
    assert changed is True
    assert m.get("stitched_3.jpg").report_photo_num == 2
    assert m.get("stitched_1.jpg").report_photo_num == 1


def test_nothing_new_reports_no_change():
    m = _manifest(1, 2)
    assert E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 1},
                                     {"timestamp": 2, "reportPhotoNum": 2}]) is False


def test_a_photo_the_server_did_not_list_is_kept():
    m = _manifest(1, 2)
    E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 1}])
    assert m.get("stitched_2.jpg").report_photo_num == 2
    assert len(m.photos) == 2


def test_a_photo_only_the_server_has_is_not_added():
    m = _manifest(1)
    E.apply_photo_refresh(m, [{"timestamp": 9, "reportPhotoNum": 1}])
    assert list(m.photos) == ["stitched_1.jpg"]


def test_server_surface_fields_are_updated_and_the_local_edit_kept():
    m = _manifest(1)
    e = m.get("stitched_1.jpg")
    e.surface, e.surface_edit, e.delete_pending = "wall", "floor", True
    changed = E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 1,
                                         "surface": "ceiling", "tiltDeg": 12.5,
                                         "tiltSource": "manual"}])
    assert changed is True
    assert (e.surface, e.tilt_deg, e.tilt_source) == ("ceiling", 12.5, "manual")
    assert e.surface_edit == "floor" and e.delete_pending is True


def test_missing_surface_fields_leave_the_local_values():
    # The live server does not send surface / tiltDeg / tiltSource yet: a
    # missing key must not wipe what the photo has (e.g. a just-uploaded surface).
    m = _manifest(1)
    e = m.get("stitched_1.jpg")
    e.surface, e.tilt_deg, e.tilt_source = "wall", 3.0, "auto"
    assert E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 1}]) is False
    assert (e.surface, e.tilt_deg, e.tilt_source) == ("wall", 3.0, "auto")


def test_surface_fields_sent_as_null_count_as_null():
    m = _manifest(1)
    e = m.get("stitched_1.jpg")
    e.surface, e.tilt_deg, e.tilt_source = "wall", 3.0, "auto"
    assert E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 1,
                                      "surface": None, "tiltDeg": None,
                                      "tiltSource": None}]) is True
    assert (e.surface, e.tilt_deg, e.tilt_source) == (None, None, None)


def test_each_surface_field_is_taken_only_when_sent():
    m = _manifest(1)
    e = m.get("stitched_1.jpg")
    e.surface, e.tilt_deg, e.tilt_source = "wall", 3.0, "auto"
    E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 4, "tiltDeg": 7}])
    assert (e.report_photo_num, e.surface, e.tilt_deg, e.tilt_source) == (
        4, "wall", 7.0, "auto")


def test_a_malformed_entry_is_skipped():
    m = _manifest(1)
    assert E.apply_photo_refresh(m, [{"reportPhotoNum": 4}, "x",
                                     {"timestamp": "1", "reportPhotoNum": 5}]) is False
    assert m.get("stitched_1.jpg").report_photo_num == 1


# ---------------------------------------------------------------- fetch_all_photos
class _PagedClient:
    def __init__(self, photos, page=100):
        self.photos, self.calls = photos, []

    def list_photos(self, session_id, *, offset=0, limit=100, **_kw):
        self.calls.append((session_id, offset, limit))
        return {"photos": self.photos[offset:offset + limit], "total": len(self.photos)}


def test_fetch_all_photos_follows_the_pages():
    from labeling_tool.api.photos import fetch_all_photos
    photos = [{"timestamp": n} for n in range(250)]
    client = _PagedClient(photos)
    assert fetch_all_photos(client, 45) == photos
    assert client.calls == [(45, 0, 100), (45, 100, 100), (45, 200, 100)]


def test_the_fetch_dialog_uses_the_shared_fetch():
    from labeling_tool.ui.fetch_dialog import FetchDialog
    client = _PagedClient([{"timestamp": 1}])
    assert FetchDialog._fetch_all_photos(client, 7) == [{"timestamp": 1}]


# ---------------------------------------------------------------- the worker
def _run(client):
    from labeling_tool.ui.photo_refresh_worker import (
        PhotoRefreshRunnable, PhotoRefreshSignals)
    signals = PhotoRefreshSignals()
    got = []
    signals.finished.connect(lambda _generation, photos: got.append(photos))
    PhotoRefreshRunnable(client, 45, signals).run()
    QApplication.processEvents()
    return got


def test_the_worker_hands_over_every_photo():
    photos = [{"timestamp": n} for n in range(3)]
    assert _run(_PagedClient(photos)) == [photos]


def test_the_worker_reports_a_failure_as_none():
    class Broken:
        def list_photos(self, *a, **k):
            raise ConnectionError("offline")
    assert _run(Broken()) == [None]


def test_the_worker_tells_its_generation():
    from labeling_tool.ui.photo_refresh_worker import (
        PhotoRefreshRunnable, PhotoRefreshSignals)
    signals = PhotoRefreshSignals()
    got = []
    signals.finished.connect(lambda g, p: got.append((g, p)))
    PhotoRefreshRunnable(_PagedClient([{"timestamp": 1}]), 45, signals, 3).run()
    QApplication.processEvents()
    assert got == [(3, [{"timestamp": 1}])]


def test_the_worker_reports_only_through_finished():
    from labeling_tool.ui.photo_refresh_worker import PhotoRefreshSignals
    assert not hasattr(PhotoRefreshSignals, "done")


# ---------------------------------------------------------------- server_missing
def test_a_listed_photo_is_no_longer_missing():
    m = _manifest(1, 2)
    m.get("stitched_1.jpg").server_missing = True
    m.get("stitched_2.jpg").server_missing = True
    changed = E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 1}])
    assert changed is True
    assert m.get("stitched_1.jpg").server_missing is False
    assert m.get("stitched_2.jpg").server_missing is True


def test_missing_photos_send_no_edits():
    m = _manifest(1, 2, 3)
    for n in (1, 2, 3):
        e = m.get(f"stitched_{n}.jpg")
        e.surface_edit = "wall"
    m.get("stitched_3.jpg").delete_pending = True
    m.get("stitched_2.jpg").server_missing = True
    m.get("stitched_3.jpg").server_missing = True
    entries = list(m.photos.values())
    assert E.surface_updates(entries) == [{"timestamp": 1, "surface": "wall"}]
    assert E.deletes(entries) == []


# ------------------------------------------- full list: photos gone from the server
def test_a_full_list_flags_the_photos_it_does_not_list_as_missing():
    # job 72 on a real PC: photo 5 deleted on the server, photo 6 renumbered
    # to 5 -- the deleted one must not keep "72-5" beside the new 5.
    m = _manifest(4, 5, 6)
    changed = E.apply_photo_refresh(
        m, [{"timestamp": 4, "reportPhotoNum": 4},
            {"timestamp": 6, "reportPhotoNum": 5}], full_list=True)
    assert changed is True
    assert m.get("stitched_5.jpg").server_missing is True
    assert m.get("stitched_6.jpg").report_photo_num == 5
    assert m.get("stitched_4.jpg").server_missing is False
    assert len(m.photos) == 3                   # local files are never dropped here


def test_a_partial_list_never_flags_photos_missing():
    m = _manifest(1, 2)
    E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 1}])
    assert m.get("stitched_2.jpg").server_missing is False


def test_an_empty_full_list_flags_nothing():
    # a job the server lists with no photos is more likely a server hiccup
    # than every photo deleted: keep the job as it is
    m = _manifest(1, 2)
    assert E.apply_photo_refresh(m, [], full_list=True) is False
    assert not any(e.server_missing for e in m.photos.values())


def test_an_already_missing_photo_reports_no_change():
    m = _manifest(1, 2)
    m.get("stitched_2.jpg").server_missing = True
    assert E.apply_photo_refresh(m, [{"timestamp": 1, "reportPhotoNum": 1}],
                                 full_list=True) is False


# ------------------------------------------- is the list the whole job?
class _Pages:
    """A server answering pages of `size` (it may cap the limit)."""

    def __init__(self, photos, size=100, total="len"):
        self.photos, self.size = photos, size
        self.total = len(photos) if total == "len" else total

    def list_photos(self, session_id, *, offset=0, limit=100, **_kw):
        page = {"photos": self.photos[offset:offset + min(limit, self.size)]}
        if self.total is not None:
            page["total"] = self.total
        return page


def test_a_whole_list_is_complete():
    from labeling_tool.api.photos import fetch_all_photos
    photos = [{"timestamp": n} for n in range(250)]
    got = fetch_all_photos(_Pages(photos), 45)
    assert got == photos and got.complete is True


def test_a_server_capping_the_page_size_loses_no_photo():
    from labeling_tool.api.photos import fetch_all_photos
    photos = [{"timestamp": n} for n in range(150)]
    got = fetch_all_photos(_Pages(photos, size=50), 45)
    assert got == photos and got.complete is True


def test_no_total_is_not_complete():
    from labeling_tool.api.photos import fetch_all_photos
    got = fetch_all_photos(_Pages([{"timestamp": 1}], total=None), 45)
    assert got.complete is False


def test_a_repeated_photo_is_not_complete():
    # a photo deleted between two page reads shifts the later pages: one
    # photo is skipped and another read twice
    from labeling_tool.api.photos import fetch_all_photos
    photos = [{"timestamp": 1}, {"timestamp": 2}, {"timestamp": 2}]
    assert fetch_all_photos(_Pages(photos), 45).complete is False


def test_fewer_photos_than_the_total_is_not_complete():
    from labeling_tool.api.photos import fetch_all_photos
    got = fetch_all_photos(_Pages([{"timestamp": 1}], total=3), 45)
    assert got.complete is False
