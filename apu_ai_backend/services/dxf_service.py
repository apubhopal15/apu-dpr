import io

import ezdxf


def dxf_summary_bytes(data: bytes) -> dict:
    text = data.decode("utf-8", "ignore")
    doc = ezdxf.read(io.StringIO(text))
    modelspace = doc.modelspace()
    counts = {}
    layers = set()
    for entity in modelspace:
        dxftype = entity.dxftype()
        counts[dxftype] = counts.get(dxftype, 0) + 1
        try:
            layers.add(entity.dxf.layer)
        except Exception:
            pass
    return {
        "entities": counts,
        "layers": sorted(layers),
        "entity_count": sum(counts.values()),
    }
