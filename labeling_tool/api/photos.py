"""The job's photo list (V1 metadata), every page of it."""

from __future__ import annotations

_PAGE = 100


class PhotoList(list):
    """The photos read, plus whether they are provably the WHOLE job: the
    server sent a total, that many photos arrived, and no timestamp came
    twice (a photo deleted on the server between two pages shifts the later
    pages, which can skip one photo and repeat another). Only a complete
    list may mark the photos it lacks as gone from the server."""

    complete: bool = False


def fetch_all_photos(client, session_id: int) -> PhotoList:
    """Fetch the full photo list of a job (metadata only, paginated).

    Shared by the fetch dialog and the refreshes of the labeling window; a
    range is applied by the caller (filter_photos_by_range)."""
    out = PhotoList()
    offset = 0
    total = None
    while True:
        page = client.list_photos(session_id, offset=offset, limit=_PAGE)
        photos = page["photos"]
        out.extend(photos)
        total = page.get("total")
        # step by what arrived: a server capping limit below _PAGE would
        # otherwise skip photos
        offset += len(photos)
        if not photos or offset >= (total if isinstance(total, int) else len(out)):
            break
    stamps = [p.get("timestamp") for p in out if isinstance(p, dict)]
    out.complete = (isinstance(total, int) and not isinstance(total, bool)
                    and len(out) == total and len(stamps) == len(out)
                    and len(set(stamps)) == len(stamps))
    return out
