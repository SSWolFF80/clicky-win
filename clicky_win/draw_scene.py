"""Сцена рисования: собирает фигуры из «программы» (тегов модели) и применяет правки.

Модель присылает не картинку, а набор команд — как в HeyClicky, где ответ это
программа для движка рисования. Здесь команды превращаются в примитивы, а
правки (MOVE / RECOLOR / ERASE / SCALE) меняют уже нарисованное: поэтому схему
можно «оживить» — подвинуть блок, перекрасить, стереть лишнее, — а не только
показать статичный кадр.

Биты ([BEAT]) делят рисунок на шаги: каждый шаг рисуется в свой момент, поэтому
объяснение идёт по порядку, как рассказ у доски.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import draw_pieces as dp


@dataclass
class Op:
    """Одна команда рисования из ответа модели."""

    name: str                       # POINT / FRAME / ARROW / PAPER / ...
    args: list[str] = field(default_factory=list)


@dataclass
class Piece:
    """Нарисованная фигура: примитивы + габарит + шаг, на котором появилась."""

    pid: str
    role: str
    prims: list[dp.Prim]
    box: tuple[float, float, float, float]
    beat: int = 0
    color: str = dp.INK
    image: bytes | None = None      # PHOTO: байты картинки для оверлея

    def shift(self, dx: float, dy: float) -> None:
        for prim in self.prims:
            prim.pts = [(px + dx, py + dy) for px, py in prim.pts]
        x, y, w, h = self.box
        self.box = (x + dx, y + dy, w, h)

    def scale(self, k: float) -> None:
        k = max(0.2, min(4.0, float(k)))
        x, y, w, h = self.box
        cx, cy = x + w / 2.0, y + h / 2.0
        for prim in self.prims:
            prim.pts = [(cx + (px - cx) * k, cy + (py - cy) * k) for px, py in prim.pts]
        self.box = (cx - w * k / 2.0, cy - h * k / 2.0, w * k, h * k)

    def recolor(self, colour: str) -> None:
        self.color = colour
        for prim in self.prims:
            if prim.role in ("paper", "board", "stage", "label", "key", "heading"):
                continue
            if prim.stroke:
                prim.stroke = colour
            if prim.fill and prim.fill_alpha > 0:
                prim.fill = colour


@dataclass
class Scene:
    """Готовая сцена: примитивы по шагам + реестр фигур для правок."""

    pieces: list[Piece] = field(default_factory=list)
    labels: list[Piece] = field(default_factory=list)
    beats: int = 1
    screen: tuple[float, float] = (1920.0, 1080.0)
    screen_number: int | None = None   # [SCREEN:n] — на каком мониторе рисуем
    ink: str = dp.INK
    cheered: bool = False              # [CHEER:] — не больше одной на рисунок

    def by_id(self, pid: str) -> Piece | None:
        wanted = str(pid).strip().lower()
        for piece in self.pieces:
            if piece.pid.lower() == wanted:
                return piece
        return None

    def all_prims(self) -> list[tuple[dp.Prim, int]]:
        """Все примитивы с номером шага (для отрисовки по битам)."""
        out: list[tuple[dp.Prim, int]] = []
        for piece in self.pieces + self.labels:
            for prim in piece.prims:
                out.append((prim, piece.beat))
        return out

    def box_of_all(self) -> tuple[float, float, float, float] | None:
        boxes = [p.box for p in self.pieces if p.role not in ("stage", "board", "paper")]
        if not boxes:
            return None
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[0] + b[2] for b in boxes)
        y1 = max(b[1] + b[3] for b in boxes)
        return x0, y0, x1 - x0, y1 - y0


PAPER_COLOURS = ("butter", "mint", "peach", "lilac", "sky", "white", "news")


def _num(token: str, default: float = 0.0) -> float:
    try:
        return float(str(token).strip().replace(",", ""))
    except (TypeError, ValueError):
        return default


def _nums(text: str, count: int) -> list[float]:
    raw = re.split(r"[,\s]+", (text or "").strip())
    values = [_num(part, 0.0) for part in raw if part.strip() != ""]
    while len(values) < count:
        values.append(0.0)
    return values[:count]


def _split_label(body: str) -> tuple[str, str]:
    """'x,y,w,h:подпись' -> ('x,y,w,h', 'подпись')."""
    if ":" in body:
        head, tail = body.split(":", 1)
        return head.strip(), tail.strip()
    return body.strip(), ""


def _pipe_parts(text: str, limit: int = 6) -> list[str]:
    return [part.strip() for part in str(text or "").split("|")][:limit]


def _csv(text: str) -> list[str]:
    return [part.strip() for part in str(text or "").split(",") if part.strip()]


class SceneBuilder:
    """Строит сцену из команд; помнит текущий цвет, шаг и реестр фигур."""

    def __init__(self, screen: tuple[float, float] = (1920.0, 1080.0)) -> None:
        self.scene = Scene(screen=screen)
        self.beat = 0
        self.ink = dp.INK
        self._counter = 0
        self._role_counter: dict[str, int] = {}

    # ------------------------------------------------------------- внутреннее

    def _new_id(self, role: str) -> str:
        """id по роли: первая стрелка — arrow1, вторая — arrow2 (предсказуемо для модели)."""
        self._counter += 1
        index = self._role_counter.get(role, 0) + 1
        self._role_counter[role] = index
        return f"{role}{index}"

    def _add(self, role: str, prims: list[dp.Prim], box, beat: int | None = None) -> Piece:
        pid = self._new_id(role)
        for prim in prims:
            if not prim.piece:
                prim.piece = pid
        piece = Piece(pid=pid, role=role, prims=prims,
                      box=box or (0.0, 0.0, 0.0, 0.0),
                      beat=self.beat if beat is None else beat, color=self.ink)
        self.scene.pieces.append(piece)
        return piece

    def _add_label(self, prims: list[dp.Prim], box,
                   role: str = "label") -> Piece:
        """Подпись-пилюля: если она налезает на другую подпись — сдвигаем.

        В оригинале (label()) пилюля, севшая на другую пилюлю, «шагает» вниз, а
        потом вверх, пока не освободится: [1, 2, 3, -1, -2, -3] шага по
        (высота + 4). Иначе подпись к соседней фигуре закрывала слова соседней
        подписи — на плотных схемах это читалось как каша.
        """
        height = float(box[3]) if box and len(box) > 3 else 22.8
        step = height + 4.0
        left, top = float(box[0]), float(box[1])
        width, tall = float(box[2]), float(box[3])

        def clashes(shift: float) -> bool:
            for other in self.scene.labels:
                obox = getattr(other, "box", None)
                if not obox or len(obox) < 4:
                    continue
                ox, oy, ow, oh = (float(obox[0]), float(obox[1]),
                                  float(obox[2]), float(obox[3]))
                if left < ox + ow and ox < left + width \
                        and top + shift < oy + oh and oy < top + shift + tall:
                    return True
            return False

        shift = 0.0
        if clashes(0.0):
            for k in (1, 2, 3, -1, -2, -3):
                if not clashes(k * step):
                    shift = k * step
                    break
        if shift:
            for prim in prims:
                prim.pts = [(px, py + shift) for px, py in prim.pts]
            box = (box[0], box[1] + shift, box[2], box[3])

        pid = self._new_id("label")
        for prim in prims:
            prim.piece = pid
        piece = Piece(pid=pid, role=role, prims=prims, box=box,
                      beat=self.beat, color=self.ink)
        self.scene.labels.append(piece)
        return piece

    # --------------------------------------------------------------- команды

    def apply(self, op: Op) -> None:
        name = (op.name or "").upper()
        handler = getattr(self, f"_op_{name.lower()}", None)
        if handler is not None:
            handler(*op.args)

    # ------------------------------------------------- марки JS-программы

    def apply_marks(self, marks: list[dict]) -> None:
        """Применить марки JS-движка (draw_js): фигуры из программы модели.

        Это тот же API, что в оригинале (clicky-draw-engine.js): модель пишет
        JS-программу с say/label/paper/figure и т.д.; мы исполняем её в
        QJSEngine и превращаем марки в примитивы.
        """
        figure_parts: list[dict] = []
        stage: dict | None = None
        say_beat = 0
        for mark in marks:
            do = str(mark.get("do") or "")
            if do == "stage3d":
                # предыдущая сцена завершена — рисуем её
                if stage is not None and figure_parts:
                    self._flush_figure(stage, figure_parts)
                stage, figure_parts = mark, []
            elif do in ("part3d", "label3d"):
                if stage is not None:
                    figure_parts.append(mark)
                continue
            elif do == "button":
                self._js_button(mark)
                continue
            elif do == "asknext":
                self._js_asknext(mark)
                continue
            elif do == "say":
                # say-строка: всё после неё — новый бит (пейсинг речи)
                self.beat = say_beat = say_beat + 1
                self.scene.beats = max(self.scene.beats, self.beat + 1)
                continue
            else:
                if stage is not None and figure_parts:
                    self._flush_figure(stage, figure_parts)
                    stage, figure_parts = None, []
                self._apply_js_mark(do, mark)

        if stage is not None and figure_parts:
            self._flush_figure(stage, figure_parts)

    def _flush_figure(self, stage: dict, parts: list[dict]) -> None:
        """Сцена figure() + её части → сплошные освещённые тела."""
        from . import figure3d

        prims, box = figure3d.figure_prims(stage, parts, ink=self.ink)
        if prims:
            self._add("figure", prims, box)

    def _apply_js_mark(self, do: str, mark: dict) -> None:
        """Одна 2D-марка JS-движка → примитивы (мост к нашим _op_*)."""
        at = mark.get("at") or (0, 0)
        x, y = float(at[0]), float(at[1])
        if do == "line":
            raw_pts = mark.get("pts") or []
            # line(pts) ждёт СПИСОК ПАР; слабые модели могут передать
            # плоский список или вообще одно число — выживаем, не роняем
            # программу целиком
            if not isinstance(raw_pts, (list, tuple)):
                return
            if raw_pts and isinstance(raw_pts[0], (int, float)):
                if len(raw_pts) == 4:
                    raw_pts = [(raw_pts[0], raw_pts[1]),
                               (raw_pts[2], raw_pts[3])]
                elif len(raw_pts) % 2 == 0:
                    raw_pts = [(raw_pts[i], raw_pts[i + 1])
                               for i in range(0, len(raw_pts), 2)]
                else:
                    return
            pts = []
            for p in raw_pts:
                try:
                    pts.append((float(p[0]), float(p[1])))
                except (TypeError, ValueError, IndexError, KeyError):
                    continue
            if not pts:
                return
            self._add("line", [dp.Prim(kind="line", pts=pts,
                                       stroke=dp.tone(mark.get("tone", ""), self.ink),
                                       size=float(mark.get("size", 3.0)),
                                       alpha=float(mark.get("alpha", 1.0)),
                                       arrow=bool(mark.get("arrow")),
                                       role=str(mark.get("role") or ""))],
                      _box_of_pts(pts))
            return
        if do == "text":
            text = str(mark.get("text") or "")
            if not text:
                return
            self._add("text", [dp.Prim(kind="text",
                                        pts=[(x, y)], text=text,
                                        fill=dp.tone(mark.get("tone", ""), "#FFFFFF"),
                                        size=float(mark.get("size", 16.0)),
                                        anchor=str(mark.get("anchor", "start")),
                                        style=str(mark.get("style", "hand")))],
                       (x, y - 20.0, max(40.0, len(text) * 9.0), 28.0))
            return
        if do == "label":
            text = str(mark.get("text") or "")
            if text:
                prims = dp.pill(x, y, text, color=self.ink)
                self._add_label(prims, (x, y, dp.pill_size(text)[0],
                                        dp.pill_size(text)[1]))
            return
        if do == "frame":
            w, h = float(mark.get("w", 0)), float(mark.get("h", 0))
            prims, box = dp.frame_mark(x, y, w, h,
                                       str(mark.get("text") or ""),
                                       color=self.ink)
            self._add("frame", prims, box)
            return
        if do == "paper":
            prims, content = dp.paper_card(x, y, float(mark.get("w", 520.0)),
                                           float(mark.get("h", 320.0)),
                                           title=str(mark.get("title") or ""),
                                           heading=str(mark.get("heading") or ""),
                                           subtitle=str(mark.get("subtitle") or ""),
                                           board=str(mark.get("board") or "grid"),
                                           color=self.ink)
            self._add("paper", [p for p in prims if p.role in ("paper", "board")],
                       (x - 14, y - 44, float(mark.get("w", 520.0)) + 28,
                        float(mark.get("h", 320.0)) + 74))
            return
        # остальные марки — общим путём через теговый фронтенд (параметры
        # JS-функций совпадают с нашими _op_*)
        mapping = {
            "circle": "ring", "rect": "frame", "poly": "trace",
            "arrow": "arrow", "connect": "connect", "dot": "point",
            "sticky": "sticky", "receipt": "receipt", "clipping": "clipping",
            "legend": "legend", "sources": "sources", "photo": "photo",
            "bars": "bars", "graph": "linechart", "timeline": "timeline",
            "underline": "underline", "strike": "strike", "num": "num",
            "check": "check", "cross": "cross", "cheer": "cheer",
            "highlight": "frame",
        }
        handler_name = mapping.get(do)
        if not handler_name:
            return
        handler = getattr(self, f"_op_{handler_name}", None)
        if handler is None:
            return
        try:
            handler(_js_mark_to_body(mark))
        except Exception:
            pass


    def _op_frame(self, body: str = "") -> None:
        coords, label = _split_label(body)
        x, y, w, h = _nums(coords, 4)
        radius = None
        if len(re.split(r"[,\s]+", coords.strip())) > 4:
            radius = _nums(coords, 5)[4]
        prims, box = dp.frame_mark(x, y, w, h, label, radius=radius, color=self.ink)
        self._add("frame", [p for p in prims if p.role != "label"], box)
        rest = [p for p in prims if p.role == "label"]
        if rest:
            self._add_label(rest, box)

    def _op_point(self, body: str = "", *extra: str) -> None:
        coords, label = _split_label(body)
        x, y = _nums(coords, 2)
        prims, box = dp.point_mark(x, y, label, color=self.ink)
        label_prims = [p for p in prims if p.role == "label"]
        prims = [p for p in prims if p.role != "label"]
        self._add("point", prims, box)
        if label_prims:
            self._add_label(label_prims, box)

    def _op_screen(self, body: str = "") -> None:
        """[SCREEN:2] — дальше рисуем на втором мониторе (координаты его снимка).

        Сами фигуры не рисует: запоминает, в каком пространстве они заданы, чтобы
        приложение пересчитало их через нужный экран.
        """
        numbers = _nums(body, 1)
        if numbers:
            self.scene.screen_number = int(numbers[0])

    def _op_target(self, body: str = "", *extra: str) -> None:
        """[TARGET:x,y:w,h:подпись] или [TARGET:x,y:подпись] — куда навести/нажать.

        В оригинале target() и hover() — одна и та же фигура (__pointer): если
        дали прямоугольник, это пунктирная капсула по его форме, если точку —
        круг радиусом 22. Подпись встаёт рядом пилюлей.
        """
        coords, label = _split_label(body)
        values = [v for v in re.split(r"[,\s]+", coords.strip()) if v]
        numbers = _nums(coords, 5)
        if len(values) >= 4:
            x, y, w, h = numbers[0], numbers[1], numbers[2], numbers[3]
            prims, box = dp.target_mark(x, y, w, h, label, color=self.ink)
        elif len(values) >= 2:
            x, y = numbers[0], numbers[1]
            radius = numbers[2] if len(values) >= 3 and numbers[2] > 0 else None
            prims, box = dp.target_mark(x, y, label=label, radius=radius,
                                        color=self.ink)
        else:
            return
        self._add("target", [p for p in prims if p.role != "label"], box)
        rest = [p for p in prims if p.role == "label"]
        if rest:
            self._add_label(rest, box)

    # hover в оригинале — та же фигура, что target (одна функция __pointer)
    _op_hover = _op_target

    def _op_scroll(self, body: str = "") -> None:
        """[SCROLL:x,y:up|down:подпись] — куда крутить колесо.

        Направление можно задать и словом в подписи («вверх», «down») — тогда
        это направление, а подпись остаётся штатной («scroll up»/«scroll down»),
        как в оригинале, где имя по умолчанию именно такое.
        """
        coords, label = _split_label(body)
        values = [v for v in re.split(r"[,\s]+", coords.strip()) if v]
        numbers = _nums(coords, 2)
        if len(numbers) < 2:
            return
        words = {"up": "up", "down": "down", "вверх": "up", "вниз": "down"}
        direction = "down"
        name = (label or "").strip()
        if ":" in name:
            # [SCROLL:x,y:down:подпись] — направление и подпись через двоеточие
            head, _, tail = name.partition(":")
            if head.strip().lower() in words:
                direction = words[head.strip().lower()]
                name = tail.strip()
            else:
                name = (head + tail).strip() or head.strip()
        elif name.lower() in words:
            direction = words[name.lower()]
            name = ""
        for value in values[2:]:
            if value.strip().lower() in words:
                direction = words[value.strip().lower()]
                break
        prims, box = dp.scroll_mark(numbers[0], numbers[1], direction,
                                    name or None, color=self.ink)
        self._add("scroll", [p for p in prims if p.role != "label"], box)
        rest = [p for p in prims if p.role == "label"]
        if rest:
            self._add_label(rest, box)

    def _op_ring(self, body: str = "") -> None:
        coords, label = _split_label(body)
        x, y, w, h = _nums(coords, 4)
        prims, box = dp.ring_mark(x, y, w, h, label, color=self.ink)
        self._add("ring", [p for p in prims if p.role != "label"], box)
        rest = [p for p in prims if p.role == "label"]
        if rest:
            self._add_label(rest, box)

    def _op_underline(self, body: str = "") -> None:
        coords, _ = _split_label(body)
        x, y, w = _nums(coords, 3)
        prims, box = dp.underline_mark(x, y, w or 120.0, color=self.ink)
        self._add("underline", prims, box)

    def _op_strike(self, body: str = "") -> None:
        coords, _ = _split_label(body)
        x, y, w = _nums(coords, 3)
        prims, box = dp.strike_mark(x, y, w or 120.0)
        self._add("strike", prims, box)

    def _op_check(self, body: str = "") -> None:
        coords, _ = _split_label(body)
        x, y = _nums(coords, 2)
        prims, box = dp.check_mark(x, y)
        self._add("check", prims, box)

    def _op_cross(self, body: str = "") -> None:
        coords, _ = _split_label(body)
        x, y = _nums(coords, 2)
        prims, box = dp.cross_mark(x, y)
        self._add("cross", prims, box)

    def _op_num(self, body: str = "") -> None:
        coords, number = _split_label(body)
        x, y = _nums(coords, 2)
        prims, box = dp.num_mark(x, y, number or "1", color=self.ink)
        self._add("num", prims, box)

    def _op_tag(self, body: str = "") -> None:
        """[TAG:x,y:words] — ярлык. В оригинале tag() = label(): та же пилюля,
        поэтому он и участвует в том же «шагании» от чужих подписей."""
        coords, text = _split_label(body)
        x, y = _nums(coords, 2)
        prims, box = dp.tag_mark(x, y, text or "тут")
        self._add_label(prims, box, role="tag")

    def _op_write(self, body: str = "") -> None:
        coords, text = _split_label(body)
        x, y = _nums(coords, 2)
        if not text:
            return
        prim = dp.Prim(kind="text", pts=[(x, y)], text=text, fill=self.ink,
                       size=18.0, style="hand", weight=600)
        self._add("write", [prim], (x, y - 18, dp.text_width(text, 18.0), 22.0))

    # ------------------------------------------------------------- стрелки

    def _op_arrow(self, body: str = "") -> None:
        coords, label = _split_label(body)
        values = _nums(coords, 5)
        x1, y1, x2, y2 = values[:4]
        bend = values[4] if len(values) > 4 else 0.0
        prims, box = dp.arrow_mark(x1, y1, x2, y2, label, bend=bend, color=self.ink)
        self._add("arrow", [p for p in prims if p.role != "label"], box)
        rest = [p for p in prims if p.role == "label"]
        if rest:
            self._add_label(rest, box)

    def _op_connect(self, body: str = "") -> None:
        coords, label = _split_label(body)
        values = _nums(coords, 4)
        prims, box = dp.arrow_mark(values[0], values[1], values[2], values[3],
                                   label, curved=True, color=self.ink)
        self._add("connect", [p for p in prims if p.role != "label"], box)
        rest = [p for p in prims if p.role == "label"]
        if rest:
            self._add_label(rest, box)

    def _op_tie(self, body: str = "") -> None:
        """[TIE:x1,y1,bx,by,bw,bh] — тонкая стрелка от подписи к краю рамки.

        В оригинале tie(from, box): стрелка целится в центр блока, но
        обрывается на его границе, чтобы не закрывать содержимое. Так на
        листах связывают слова с картинкой.
        """
        coords, _label = _split_label(body)
        numbers = _nums(coords, 6)
        if len(numbers) < 6:
            return
        x, y = numbers[0], numbers[1]
        box = (numbers[2], numbers[3], numbers[4], numbers[5])
        prims, tbox = dp.tie_mark(x, y, box, color=self.ink)
        if prims:
            self._add("tie", prims, tbox or box)

    def _op_cheer(self, body: str = "") -> None:
        """[CHEER:x,y:мордочка] — одна «мордочка Clicky» на рисунок.

        Оригинал разрешает её только один раз (`__cheered`) и только как знак
        «получилось»: вторая уже не рисуется.
        """
        if getattr(self.scene, "cheered", False):
            return
        coords, face = _split_label(body)
        x, y = _nums(coords, 2)
        prims, box = dp.cheer_mark(x, y, face, color=self.ink)
        self.scene.cheered = True
        self._add("cheer", prims, box)

    def _op_trace(self, body: str = "") -> None:
        coords, label = _split_label(body)
        tokens = re.findall(r"-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?", coords)
        points = [tuple(_nums(tok, 2)) for tok in tokens]
        prims, box = dp.trace_mark(points, label, close="close" in body.lower(),
                                   color=self.ink,
                                   fill_alpha=0.08 if "fill" in body.lower() else 0.0)
        if prims:
            self._add("trace", [p for p in prims if p.role != "label"], box)
            rest = [p for p in prims if p.role == "label"]
            if rest:
                self._add_label(rest, box)

    def _op_spotlight(self, body: str = "") -> None:
        coords, _ = _split_label(body)
        values = _nums(coords, 4)
        if str(coords).strip().lower() in ("", "all", "none"):
            prims = dp.spotlight_mark(None, None, 0, 0, self.scene.screen)
            self._add("stage", prims, (0, 0, *self.scene.screen), beat=0)
            return
        x, y, w, h = values
        prims = dp.spotlight_mark(x, y, w, h, self.scene.screen)
        self._add("stage", prims, (x, y, w, h), beat=0)

    def _op_figure(self, body: str = "") -> None:
        """[FIGURE:x,y,scale:kind:опции] — 3D-фигура оригинального набора.

        16 видов как в clicky-three-parts.js: box, cyl, cone, tube, arrow,
        lathe, sphere, torus, capsule, pipe, spring, gear, extrude, blob,
        poly, surface. Каркас проецируется перспективой (Scene3D): фигура
        стоит в точке (x,y) экрана, scale задаёт размер, turn/spin — ракурс.
        """
        from . import figures3d

        parts = str(body or "").split(":", 2)
        if len(parts) < 2:
            return
        coords = parts[0]
        kind = parts[1].strip().lower()
        if kind not in figures3d.WIREFRAMES:
            return
        values = _nums(coords, 3)
        x, y, scale = values[0], values[1], (values[2] or 1.0)
        scale = max(0.2, min(4.0, scale if scale else 1.0))

        options: dict[str, str] = {}
        for token in (parts[2] if len(parts) > 2 else "").split(","):
            if "=" in token:
                key, _, value = token.partition("=")
                options[key.strip()] = value.strip()

        edges = figures3d.figure_wire(kind, options)
        turn = 0.0
        spin = 0.0
        try:
            turn = float(options.get("turn", "0") or 0.0)
            spin = float(options.get("spin", "0") or 0.0)
        except ValueError:
            pass
        edges = figures3d.rotate_edges(edges, turn, spin)
        if not edges:
            return

        # перспективная проекция: фигура «стоит» на плоскости экрана в (x, y)
        from .scene3d import Scene3D

        scene3d = Scene3D(x, y, depth=1500.0)
        stroke = self.ink
        polys: list[dp.Prim] = []
        for (x1, y1, z1), (x2, y2, z2) in edges:
            # модельные координаты: Y растёт вверх; экран: Y вниз.
            sx1, sy1, _ = scene3d.project(x * 0 + x1 * scale,
                                          y - y1 * scale, z1 * scale)
            sx2, sy2, _ = scene3d.project(x + x2 * scale,
                                          y - y2 * scale, z2 * scale)
            polys.append(dp.Prim(kind="line",
                                  pts=[(sx1, sy1), (sx2, sy2)],
                                  stroke=stroke, size=1.6,
                                  alpha=0.9, role="figure"))
        if not polys:
            return
        bounds = figures3d.edges_bounds(edges)
        box = (x + bounds[0] * scale - 10, y - (bounds[1] + bounds[3]) * scale - 10,
               bounds[2] * scale + 20, bounds[3] * scale + 20)
        self._add("figure", polys, box)

    def _op_photo(self, body: str = "") -> None:
        """[PHOTO:x,y,w:запрос] — фото-полароид с настоящей картинкой.

        Картинка ищется по запросу (Wikipedia REST, фолбэк picsum) и
        вписывается в окно карточки; без сети — карточка-заглушка
        с подписью. Байты картинки кладём в piece.image для оверлея.
        """
        from . import photo as photo_mod

        coords, query = _split_label(body)
        values = _nums(coords, 3)
        if len(values) < 2 or not (query or "").strip():
            return
        x, y = values[0], values[1]
        w = values[2] if len(values) > 2 and values[2] > 0 else 260.0
        w = max(120.0, min(520.0, w))
        try:
            data, source = photo_mod.fetch_photo(query.strip())
        except Exception:
            data, source = None, ""
        prims, box = dp.photo_card(x, y, w, w * 0.75, query.strip()[:40],
                                   source=source, color=self.ink)
        if data:
            for prim in prims:
                if prim.role == "photo-window":
                    prim.image = data
        piece = self._add("photo", prims, box)
        piece.image = data  # байты картинки; None = рамка-заглушка

    # ------------------------------------------------------------- листочки

    def _op_paper(self, body: str = "") -> None:
        coords, title = _split_label(body)
        x, y, w, h = _nums(coords, 4)
        parts = _pipe_parts(title)
        heading = parts[0] if parts else ""
        subtitle = parts[1] if len(parts) > 1 else ""
        board = "grid"
        for candidate in ("grid", "dots", "plain"):
            if candidate in [p.lower() for p in parts[1:]]:
                board = candidate
        prims, content = dp.paper_card(x, y, w or 520.0, h or 320.0, title=heading,
                                       heading=heading, subtitle=subtitle, board=board,
                                       color=self.ink)
        self._add("paper", [p for p in prims if p.role in ("paper", "board")],
                  (x - 14, y - 44, (w or 520.0) + 28, (h or 320.0) + 74))
        # заголовок и подзаголовок — отдельной фигурой, чтобы их можно было двигать
        head_prims = [p for p in prims if p.role == "heading"]
        if head_prims:
            self._add("heading", head_prims, content[:2] + (content[2], 60.0))

    def _op_sticky(self, body: str = "") -> None:
        # STICKY:x,y:butter:текст  или  STICKY:x,y:текст
        parts = str(body or "").split(":", 2)
        coords = parts[0] if parts else ""
        paper = "butter"
        text = parts[1] if len(parts) > 1 else ""
        if len(parts) > 2:
            candidate = parts[1].strip().lower()
            if candidate in PAPER_COLOURS:
                paper = candidate
                text = parts[2]
            else:
                text = parts[1] + ":" + parts[2]
        values = re.split(r"[,\s]+", coords.strip())
        x = _num(values[0] if len(values) > 0 else 0)
        y = _num(values[1] if len(values) > 1 else 0)
        w = _num(values[2], 170.0) if len(values) > 2 else 170.0
        prims, box = dp.sticky_note(x, y, text.strip() or "…", paper=paper, color=self.ink,
                                    w=w or 170.0)
        self._add("sticky", prims, box)

    def _op_receipt(self, body: str = "") -> None:
        coords, rest = _split_label(body)
        values = re.split(r"[,\s]+", coords.strip())
        x = _num(values[0] if values else 0)
        y = _num(values[1] if len(values) > 1 else 0)
        w = _num(values[2], 250.0) if len(values) > 2 else 250.0
        parts = _pipe_parts(rest, 10)
        title = parts[0] if parts else ""
        prims, box = dp.receipt_card(x, y, title, parts[1:], w=w or 250.0, color=self.ink)
        self._add("receipt", prims, box)

    def _op_clipping(self, body: str = "") -> None:
        coords, rest = _split_label(body)
        values = re.split(r"[,\s]+", coords.strip())
        x = _num(values[0] if values else 0)
        y = _num(values[1] if len(values) > 1 else 0)
        w = _num(values[2], 340.0) if len(values) > 2 else 340.0
        parts = _pipe_parts(rest, 6)
        title = parts[0] if parts else ""
        text = parts[1] if len(parts) > 1 else ""
        source = parts[2] if len(parts) > 2 else ""
        prims, box = dp.clipping_card(x, y, w or 340.0, title, text, source, color=self.ink)
        self._add("clipping", prims, box)

    # ------------------------------------------------------------- данные

    def _op_legend(self, body: str = "") -> None:
        coords, rest = _split_label(body)
        x, y = _nums(coords, 2)
        items = []
        for chunk in _csv(rest):
            if "=" in chunk:
                name, words = chunk.split("=", 1)
                items.append((name.strip(), words.strip()))
            else:
                items.append(("grey", chunk))
        prims, box = dp.legend_row(x, y, items)
        self._add("legend", prims, box)

    def _op_sources(self, body: str = "") -> None:
        coords, rest = _split_label(body)
        x, y = _nums(coords, 2)
        prims, box = dp.sources_row(x, y, _csv(rest), color=self.ink)
        if prims:
            self._add("sources", prims, box)

    def _op_ask(self, body: str = "") -> None:
        """[ASK:x,y:вопрос] — пилюля-кнопка: щёлкнул и Clicky отвечает."""
        coords, rest = _split_label(body)
        x, y = _nums(coords, 2)
        text = (rest or "").strip()
        if not text:
            return
        prims, box = dp.question_pill(x, y, text, color=self.ink)
        self._add("ask", prims, box)

    def _op_questions(self, body: str = "") -> None:
        """[QUESTIONS:x,y:вопрос1|вопрос2] — ряд пилюль-вопросов под рисунком.

        Третий номер (x,y,900) — предельная ширина ряда; если модель написала
        его через двоеточие, тоже понимаем и не тащим в текст вопроса.
        """
        coords, rest = _split_label(body)
        values = _nums(coords, 3)
        x = values[0] if len(values) > 0 else 0.0
        y = values[1] if len(values) > 1 else 0.0
        width = values[2] if len(values) > 2 else 900.0
        rest = (rest or "").strip()
        head, sep, tail = rest.partition(":")
        if sep and head.strip().replace(".", "", 1).isdigit():
            width = _num(head, width)
            rest = tail
        texts = [chunk.strip() for chunk in _pipe_parts(rest) if chunk.strip()]
        if not texts:
            texts = [chunk.strip() for chunk in _csv(rest) if chunk.strip()]
        prims, boxes = dp.question_row(x, y, texts, max_width=width or 900.0, color=self.ink)
        if prims and boxes:
            left = min(b[0] for b in boxes)
            top = min(b[1] for b in boxes)
            right = max(b[0] + b[2] for b in boxes)
            bottom = max(b[1] + b[3] for b in boxes)
            self._add("ask", prims, (left, top, right - left, bottom - top))

    # ------------------------------------------------- кнопки JS-программы

    def _js_button(self, mark: dict) -> None:
        """button(x, y, text, {ask}) — гелевая кнопка продолжения диалога.

        Как в оригинале: action {ask: words} — щёлкнул, и Clicky задал этот
        вопрос. Кликабельность даёт role "ask" (оверлей ловит мышь над
        пилюлями с этой ролью и вызывает _on_ask_pill).
        """
        at = mark.get("at") or (0, 0)
        x, y = float(at[0]), float(at[1])
        text = str(mark.get("text") or "").strip()
        if not text:
            return
        prims, box = dp.question_pill(x, y, text, color=self.ink)
        self._add("ask", prims, box)

    def _js_asknext(self, mark: dict) -> None:
        """askNext([[текст, вопрос], ...]) — пилюли следующих шагов.

        Как в оригинале: «the app pops up to three pills in a row» после
        ответа; щёлкнул — Clicky задал этот вопрос. centered (nextQuestions)
        — по центру экрана.
        """
        items = [i for i in (mark.get("items") or [])
                 if isinstance(i, dict) and str(i.get("text") or "").strip()]
        if not items:
            return
        texts = [str(i.get("text")).strip() for i in items]
        sw, sh = self.scene.screen
        if mark.get("centered"):
            probe, boxes = dp.question_row(0, 0, texts, max_width=900.0,
                                           color=self.ink)
            if not boxes:
                return
            row_w = max(b[0] + b[2] for b in boxes) - min(b[0] for b in boxes)
            height = max(b[1] + b[3] for b in boxes) - min(b[1] for b in boxes)
            prims, boxes = dp.question_row(sw / 2.0 - row_w / 2.0,
                                           sh / 2.0 - height / 2.0,
                                           texts, max_width=row_w + 400.0,
                                           color=self.ink)
        else:
            # «под кнопкой Clear» оригинала = нижняя часть экрана, от левого
            # края с отступом
            prims, boxes = dp.question_row(24.0, sh * 0.78, texts,
                                            max_width=900.0, color=self.ink)
        if prims and boxes:
            left = min(b[0] for b in boxes)
            top = min(b[1] for b in boxes)
            right = max(b[0] + b[2] for b in boxes)
            bottom = max(b[1] + b[3] for b in boxes)
            self._add("ask", prims, (left, top, right - left, bottom - top))

    def _op_bars(self, body: str = "") -> None:
        coords, rest = _split_label(body)
        x, y, w, h = _nums(coords, 4)
        parts = _pipe_parts(rest)
        title = parts[0] if parts else ""
        values = [_num(v) for v in _csv(parts[1])] if len(parts) > 1 else []
        labels = _csv(parts[2]) if len(parts) > 2 else None
        prims, box = dp.bar_chart(x, y, w or 360.0, h or 220.0, values, labels=labels,
                                  color=self.ink, title=title)
        self._add("chart", prims, box)

    def _op_linechart(self, body: str = "") -> None:
        coords, rest = _split_label(body)
        x, y, w, h = _nums(coords, 4)
        parts = _pipe_parts(rest)
        title = parts[0] if parts else ""
        values = [_num(v) for v in _csv(parts[1])] if len(parts) > 1 else []
        prims, box = dp.line_chart(x, y, w or 360.0, h or 200.0, values,
                                   color=self.ink, title=title)
        self._add("chart", prims, box)

    def _op_timeline(self, body: str = "") -> None:
        coords, rest = _split_label(body)
        x, y, w = _nums(coords, 3)
        events = []
        for chunk in _csv(rest):
            if "=" in chunk:
                date, label = chunk.split("=", 1)
                events.append((date.strip(), label.strip()))
            else:
                events.append((chunk, ""))
        prims, box = dp.timeline_row(x, y, w or 420.0, events, color=self.ink)
        if prims:
            self._add("timeline", prims, box)

    # ------------------------------------------------------------- правки

    def _op_beat(self, *_args) -> None:
        self.beat += 1
        self.scene.beats = max(self.scene.beats, self.beat + 1)

    def _op_ink(self, body: str = "") -> None:
        value = (body or "").strip()
        if value.startswith("#") and len(value) == 7:
            self.ink = value
        elif value:
            self.ink = dp.tone(value)
        self.scene.ink = self.ink

    def _op_move(self, body: str = "") -> None:
        values = re.split(r"[,\s]+", (body or "").strip())
        if len(values) < 3:
            return
        target, dx, dy = values[0], _num(values[1]), _num(values[2])
        for piece in self._match(target):
            piece.shift(dx, dy)

    def _op_moveto(self, body: str = "") -> None:
        values = re.split(r"[,\s]+", (body or "").strip())
        if len(values) < 3:
            return
        target, nx, ny = values[0], _num(values[1]), _num(values[2])
        for piece in self._match(target):
            piece.shift(nx - piece.box[0], ny - piece.box[1])

    def _op_scale(self, body: str = "") -> None:
        values = re.split(r"[,\s]+", (body or "").strip())
        if len(values) < 2:
            return
        for piece in self._match(values[0]):
            piece.scale(_num(values[1], 1.0))

    def _op_recolor(self, body: str = "") -> None:
        values = re.split(r"[,\s]+", (body or "").strip())
        if len(values) < 2:
            return
        colour = values[1]
        colour = colour if colour.startswith("#") else dp.tone(colour)
        for piece in self._match(values[0]):
            piece.recolor(colour)

    def _op_erase(self, body: str = "") -> None:
        for target in _csv(body):
            for piece in self._match(target):
                if piece in self.scene.pieces:
                    self.scene.pieces.remove(piece)
                if piece in self.scene.labels:
                    self.scene.labels.remove(piece)

    def _match(self, target: str) -> list[Piece]:
        """Найти фигуры по id ('p3'), роли ('arrow') или порядку ('3')."""
        wanted = str(target).strip().lower()
        if not wanted:
            return []
        pieces = self.scene.pieces + self.scene.labels
        by_id = [p for p in pieces if p.pid.lower() == wanted]
        if by_id:
            return by_id
        if wanted.isdigit():
            index = int(wanted) - 1
            return [self.scene.pieces[index]] if 0 <= index < len(self.scene.pieces) else []
        return [p for p in pieces if p.role == wanted]


# ---------------------------------------------------------------- разбор тегов

TAG_RE = re.compile(r"\[(BEAT|POINT|FRAME|RING|TARGET|HOVER|SCROLL|TIE|CHEER|"
                    r"UNDERLINE|"
                    r"STRIKE|CHECK|CROSS|NUM|TAG|"
                    r"WRITE|ARROW|CONNECT|TRACE|SPOTLIGHT|PAPER|STICKY|RECEIPT|"
                    r"CLIPPING|LEGEND|SOURCES|BARS|LINECHART|TIMELINE|INK|MOVE|"
                    r"MOVETO|SCALE|RECOLOR|ERASE|ASK|QUESTIONS|FIGURE|PHOTO|SCREEN)"
                    r"\s*:?([^\]]*)\]",
                    re.IGNORECASE)


def parse_ops(text: str) -> list[Op]:
    """Вытащить команды рисования из ответа модели (в любом месте текста)."""
    ops: list[Op] = []
    for match in TAG_RE.finditer(text or ""):
        name = match.group(1).upper()
        body = (match.group(2) or "").strip()
        ops.append(Op(name=name, args=[body] if body else []))
    return ops


def build_scene(text: str, screen: tuple[float, float] = (1920.0, 1080.0)) -> Scene:
    """Полный проход: текст ответа -> готовая сцена.

    Сначала ищем JS-программу рисовалки (```js-блок) — как в оригинале,
    где модель пишет program для движка. Если её нет, работаем со старыми
    текстовыми тегами (фолбэк для коротких ответов).
    """
    builder = SceneBuilder(screen=screen)
    from .draw_js import extract_program, run_drawing_program

    program = extract_program(text or "")
    if program:
        marks, _says, _error = run_drawing_program(program, screen)
        builder.apply_marks(marks)
        return builder.scene
    for op in parse_ops(text):
        builder.apply(op)
    return builder.scene


def strip_ops(text: str) -> str:
    """Текст ответа без команд рисования — то, что читают и озвучивают."""
    from .draw_js import strip_program

    cleaned = strip_program(TAG_RE.sub(" ", text or ""))
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def _box_of_pts(pts: list[tuple[float, float]]):
    if not pts:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _js_mark_to_body(mark: dict) -> str:
    """Марка JS → тело тега для _op_* (формат совпадает)."""
    parts: list[str] = []
    at = mark.get("at") or (0, 0)
    for value in list(at) + [mark.get("w"), mark.get("h"), mark.get("r"),
                             mark.get("rx"), mark.get("ry")]:
        if value is not None:
            try:
                parts.append(str(int(float(value))))
            except (TypeError, ValueError):
                pass
    text_bits = [mark.get("text"), mark.get("title"), mark.get("query"),
                 mark.get("caption")]
    body = ",".join(parts)
    text = next((str(t) for t in text_bits if t), "")
    return f"{body}:{text}" if text else body
