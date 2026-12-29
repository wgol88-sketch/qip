"""Вирізає людину з фото для обкладинки. Модель BiRefNet lite (MIT) працює на цьому комп'ютері, фото нікуди не надсилаються."""
import hashlib
import os
import threading

URL = "https://huggingface.co/onnx-community/BiRefNet_lite-ONNX/resolve/de15b22ba131738a16dff04aab8bdf8dc32e3ac1/onnx/model.onnx"
SHA = "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333"
SIZE = 1024
_model, _lock = [None], threading.Lock()


def model_file():
    from studio import VIDEO_DIR
    return VIDEO_DIR / "models" / "birefnet-lite.onnx"


def download(stopped=lambda: False):
    """Один раз завантажує модель, близько 225 МБ, і звіряє її з відомим відбитком."""
    import urllib.request
    f = model_file()
    if f.exists():
        return f
    f.parent.mkdir(parents=True, exist_ok=True)
    part, seen = f.with_suffix(".part"), hashlib.sha256()
    with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "Video3D/1.0"}), timeout=60) as r, open(part, "wb") as out:
        while data := r.read(1 << 20):
            if stopped():
                raise RuntimeError("Зупинено.")
            seen.update(data)
            out.write(data)
    if seen.hexdigest() != SHA:
        part.unlink()
        raise RuntimeError("Модель для вирізання завантажилась пошкодженою.")
    part.replace(f)
    return f


def mask_of(img, stopped=lambda: False):
    """Прозорість 0–1 для кожної точки картинки."""
    import numpy as np
    from PIL import Image
    if os.environ.get("VIDEO3D_FAKE_CUT"):  # тести: овал замість моделі
        y, x = np.mgrid[0:img.height, 0:img.width]
        return ((((x / img.width - .5) / .4) ** 2 + ((y / img.height - .55) / .5) ** 2) < 1).astype("float32")
    with _lock:
        if _model[0] is None:
            import onnxruntime
            _model[0] = onnxruntime.InferenceSession(str(download(stopped)), providers=["CPUExecutionProvider"])
        a = ((np.asarray(img.resize((SIZE, SIZE), Image.BILINEAR), np.float32) / 255 - [.485, .456, .406]) / [.229, .224, .225]).transpose(2, 0, 1)[None].astype(np.float32)
        out = _model[0].run(None, {_model[0].get_inputs()[0].name: a})[-1][0, 0]
    m = Image.fromarray((255 / (1 + np.exp(-np.clip(out, -30, 30)))).astype("uint8")).resize(img.size, Image.LANCZOS)
    return np.asarray(m, np.float32) / 255


def only(mask, x, y):
    """Лишає тільки ту пляму, до якої належить голова: сусіди й речі поруч відпадають."""
    import numpy as np
    from PIL import Image
    h, w = mask.shape
    k = 160 / max(h, w)
    small = np.asarray(Image.fromarray((mask * 255).astype("uint8")).resize((max(2, round(w * k)), max(2, round(h * k))), Image.BOX)) > 90
    sh, sw = small.shape
    cx, cy, keep = min(sw - 1, int(x * sw)), min(sh - 1, int(y * sh)), np.zeros_like(small)
    near = sorted(((a - cy) ** 2 + (b - cx) ** 2, a, b) for a, b in zip(*np.nonzero(small)))
    if not near or near[0][0] > (min(sh, sw) * .15) ** 2:
        return None
    todo = [near[0][1:]]
    while todo:
        a, b = todo.pop()
        if 0 <= a < sh and 0 <= b < sw and small[a, b] and not keep[a, b]:
            keep[a, b] = True
            todo += [(a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)]
    wide = keep.copy()  # край на одну точку ширший, щоб волосся не обрізалося
    wide[1:] |= keep[:-1]; wide[:-1] |= keep[1:]; wide[:, 1:] |= keep[:, :-1]; wide[:, :-1] |= keep[:, 1:]
    return mask * (np.asarray(Image.fromarray(wide.astype("uint8") * 255).resize((w, h), Image.BILINEAR), np.float32) / 255)


def thing(src, out, x, y, stopped=lambda: False):
    """Предмет цілком: літак, корабель, прилад. None, якщо він обрізаний краєм фото або зливається з тлом."""
    import numpy as np
    from PIL import Image
    img = Image.open(src).convert("RGB")
    if min(img.size) < 300:
        return None
    if max(img.size) > 1800:
        img.thumbnail((1800, 1800), Image.LANCZOS)
    m = only(mask_of(img, stopped), x, y)
    if m is None:
        return None
    solid = m > .5
    share, sure = solid.mean(), ((m > .85) | (m < .15)).mean()
    if not .04 < share < .75 or sure < .93 or max(solid[0].mean(), solid[-1].mean(), solid[:, 0].mean(), solid[:, -1].mean()) > .06:
        return None
    rows, cols = np.nonzero(solid.max(1))[0], np.nonzero(solid.max(0))[0]
    cut = img.convert("RGBA")
    cut.putalpha(Image.fromarray((np.clip((m - .08) / .88, 0, 1) * 255).astype("uint8")))
    cut.crop((cols[0], rows[0], cols[-1] + 1, rows[-1] + 1)).save(out)
    return {"w": int(cols[-1] + 1 - cols[0]), "h": int(rows[-1] + 1 - rows[0])}


def person(src, out, x, y, head, stopped=lambda: False):
    """x, y: центр голови, head: її висота, усе частками фото. Повертає місце голови на вирізаній картинці або None, якщо вийшло погано."""
    import numpy as np
    from PIL import Image
    img = Image.open(src).convert("RGB")
    W, H, hh = *img.size, max(.04, head) * img.height
    box = [max(0, round(x * W - hh * 1.7)), max(0, round(y * H - hh * .95)), min(W, round(x * W + hh * 1.7)), min(H, round(y * H + hh * 2.4))]
    if hh < 60 or box[2] - box[0] < 80 or box[3] - box[1] < 80:  # замала людина на обкладинці буде мильною
        return None
    img = img.crop(box)
    if max(img.size) > 1800:
        img.thumbnail((1800, 1800), Image.LANCZOS)
    k = img.width / (box[2] - box[0])
    hx, hy, hh = (x * W - box[0]) * k, (y * H - box[1]) * k, hh * k
    m = only(mask_of(img, stopped), hx / img.width, hy / img.height)
    if m is None:
        return None
    face = m[max(0, int(hy - hh * .25)):int(hy + hh * .25), max(0, int(hx - hh * .2)):int(hx + hh * .2)]
    rows, cols = np.nonzero(m.max(1) > .5)[0], np.nonzero(m.max(0) > .5)[0]
    if not face.size or face.mean() < .85 or not len(rows) or rows[-1] - rows[0] < hh * 1.25 or (m > .5).mean() > .93:
        return None
    a, b, c, d = cols[0], rows[0], cols[-1] + 1, rows[-1] + 1
    cut = img.convert("RGBA")
    cut.putalpha(Image.fromarray((np.clip((m - .08) / .88, 0, 1) * 255).astype("uint8")))
    cut.crop((a, b, c, d)).save(out)
    return {"hx": round(float(hx - a), 1), "hy": round(float(hy - b), 1), "hh": round(float(hh), 1)}
