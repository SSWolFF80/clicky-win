"""JS-рисовалка оригинала, исполненная в QJSEngine (V4).

Модель пишет НАСТОЯЩУЮ JS-программу как в HeyClicky (worker/src/draw/
screenDrawSkill.ts): say(...), label(...), frame(...), paper(...),
sticky(...), photo(...), figure(x, y, w, h) с частями f.cyl({r, h, at}),
f.cone(...), f.box(...), f.arrow(points)... Каждый вызов превращается
в марку (JSON) и летит в наш оверлей.

Это не «переизобретение тегов»: API один в один с оригинальным
clicky-draw-pieces.js (функции, параметры, поведение «что рисовать»).
Разница только в бэкенде: Mac-оригинал рисует CoreGraphics через
JavaScriptCore, мы — QPainter через QJSEngine (V4). 3D-фигуры оригинала
тоже поддержаны: figure() строит части и проецирует их со студийным
освещением (заливка с бликом, не каркас).

Формат ответа модели (как в оригинале — программа в ```js-блоке,
обычный текст до него):
    так, вот ракета.
    ```js
    const f = figure(420, 140, 480, 560);
    f.cyl({ r: 34, h: 180, at: [0, 60, 0], mat: 'steel' });
    f.cone({ r: 34, h: 70, at: [0, 170, 0], mat: 'paint:red' });
    f.label([0, 260, 0], 'сопло');
    say('вот корпус и нос');
    ```
"""

from __future__ import annotations

import json
import re

# ---------------------------------------------------------------------------
# JS-кусок API (перенос оригинального clicky-draw-pieces.js на наш бэкенд).
# Каждая функция пишет марку в sink.mark(JSON). Всё, что есть в оригинале
# и что модель реально использует, — здесь.
# ---------------------------------------------------------------------------

PIECES_JS = r"""
// ---- приёмник (внедряется хостом до этого файла): __sink.mark(text)
// пишет марку: {do, ...параметры}
function __m(o) { __sink.mark(JSON.stringify(o)); return o; }

// мат-хелперы как в оригинале (api в engine)
var W = (typeof __W === 'number') ? __W : 1280;
var H = (typeof __H === 'number') ? __H : 800;
var PI = Math.PI, sin = Math.sin, cos = Math.cos, abs = Math.abs,
    min = Math.min, max = Math.max, sqrt = Math.sqrt, round = Math.round,
    floor = Math.floor, ceil = Math.ceil, pow = Math.pow, atan2 = Math.atan2,
    hypot = Math.hypot, sign = Math.sign, cbrt = Math.cbrt;
function range(n) { var a = []; for (var k = 0; k < n; k++) a.push(k); return a; }
function lerp(a, b, t) { return a + (b - a) * t; }
function polar(cx, cy, r, a) { return [cx + Math.cos(a) * r, cy + Math.sin(a) * r]; }
function dist(a, b) { return Math.hypot(b[0] - a[0], b[1] - a[1]); }
function along(a, b, t) { return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]; }
function mid(a, b) { return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]; }

// say(text): строка, которая «владеет» штрихами после неё (пейсинг речи)
function say(text) { __m({ do: 'say', text: String(text == null ? '' : text) }); }

// ---- примитивы (api движка)
function line(pts, o) { return __m(Object.assign({ do: 'line', pts: pts }, o || {})); }
function curve(pts, o) { return __m(Object.assign({ do: 'line', pts: pts, smooth: true }, o || {})); }
function circle(x, y, r, o) { return __m(Object.assign({ do: 'circle', at: [x, y], r: r }, o || {})); }
function ellipse(x, y, rx, ry, o) { return __m(Object.assign({ do: 'ellipse', at: [x, y], rx: rx, ry: ry }, o || {})); }
function rect(x, y, w, h, o) { return __m(Object.assign({ do: 'rect', at: [x, y], w: w, h: h }, o || {})); }
function poly(pts, o) { return __m(Object.assign({ do: 'poly', pts: pts }, o || {})); }
function text(x, y, str, o) { return __m(Object.assign({ do: 'text', at: [x, y], text: String(str == null ? '' : str) }, o || {})); }
function write(x, y, str, o) { return __m(Object.assign({ do: 'text', at: [x, y], text: String(str == null ? '' : str), style: 'hand' }, o || {})); }
function arrow(pts, o) { return __m(Object.assign({ do: 'arrow', pts: pts }, o || {})); }
function highlight(x, y, w, h, o) { return __m(Object.assign({ do: 'highlight', at: [x, y], w: w, h: h }, o || {})); }
function dot(x, y, r, o) { return __m(Object.assign({ do: 'dot', at: [x, y], r: r }, o || {})); }
function ink(pts, o) { return __m(Object.assign({ do: 'line', pts: pts, role: 'ink' }, o || {})); }

// ---- пилюли и метки (clicky-draw-pieces.js)
function label(x, y, str, o) {
  o = o || {};
  var anchor = o.anchor || 'start';
  return __m({ do: 'label', at: [x, y], text: String(str == null ? '' : str), anchor: anchor, tone: o.tone });
}
function point(x, y, name) { return __m({ do: 'point', at: [x, y], text: String(name == null ? '' : name) }); }
function target(x, y, w, h, name) { return __m({ do: 'target', at: [x, y], w: w, h: h, text: String(name == null ? '' : name) }); }
function frame(x, y, w, h, name, o) {
  o = o || {};
  return __m({ do: 'frame', at: [x, y], w: w, h: h, text: String(name == null ? '' : name), tone: o.tone, r: o.r });
}
function ring(x, y, w, h, name, o) {
  o = o || {};
  return __m({ do: 'ring', at: [x, y], w: w, h: h, text: String(name == null ? '' : name), tone: o.tone, r: o.r });
}
function num(x, y, n, o) { return __m({ do: 'num', at: [x, y], n: n }); }
function check(x, y) { return __m({ do: 'check', at: [x, y] }); }
function cross(x, y) { return __m({ do: 'cross', at: [x, y] }); }
function strike(x, y, w) { return __m({ do: 'strike', at: [x, y], w: w }); }
function underline(x, y, w) { return __m({ do: 'underline', at: [x, y], w: w }); }
function connect(a, b, o) {
  o = o || {};
  return __m({ do: 'connect', pts: [a, b], text: o.label, bend: o.bend || 0.2 });
}
function trace(pts, o) {
  o = o || {};
  return __m({ do: 'trace', pts: pts, text: o.label, fill: o.fill });
}
function scroll(x, y, dir, name) { return __m({ do: 'scroll', at: [x, y], dir: dir || 'down', text: String(name == null ? '' : name) }); }
function cheer(x, y, face) { return __m({ do: 'cheer', at: [x, y], face: face || '(^_^)v' }); }
function tag(x, y, str) { return label(x, y, str); }

// ---- бумага (окна-карточки)
function paper(x, y, w, h, o) {
  o = o || {};
  return __m({ do: 'paper', at: [x, y], w: w, h: h,
               title: o.title, heading: o.heading, subtitle: o.subtitle, board: o.board || 'grid' });
}
function sticky(x, y, str, color, o) {
  return __m({ do: 'sticky', at: [x, y], text: String(str == null ? '' : str), color: color || 'butter' });
}
function receipt(x, y, title, items) {
  return __m({ do: 'receipt', at: [x, y], title: String(title == null ? '' : title),
               items: (items || []).map(String) });
}
function clipping(x, y, w, title, body, source) {
  return __m({ do: 'clipping', at: [x, y], w: w, title: String(title == null ? '' : title),
               body: String(body == null ? '' : body), source: String(source == null ? '' : source) });
}
function legend(x, y, items, o) {
  o = o || {};
  return __m({ do: 'legend', at: [x, y], items: (items || []).map(function (it) {
    return Array.isArray(it) ? { tone: it[0], label: String(it[1] || '') } : it;
  }), size: o.size });
}
function graph(x, y, w, h, series, o) {
  o = o || {};
  return __m({ do: 'graph', at: [x, y], w: w, h: h,
               series: (series || []).map(function (s) {
                 return Array.isArray(s) ? { data: s.map(Number) } : s;
               }), title: o.title, labels: (o.labels || []).map(String) });
}
function bars(x, y, w, h, series, o) {
  o = o || {};
  return __m({ do: 'bars', at: [x, y], w: w, h: h,
               series: (series || []).map(function (s) {
                 return Array.isArray(s) ? { data: s.map(Number), label: '' } : s;
               }), title: o.title, labels: (o.labels || []).map(String) });
}
function timeline(x, y, w, items) {
  return __m({ do: 'timeline', at: [x, y], w: w,
               items: (items || []).map(function (it) {
                 return Array.isArray(it) ? { when: String(it[0]), what: String(it[1] || '') } : it;
               }) });
}
function sources(x, y, list) {
  return __m({ do: 'sources', at: [x, y], list: (list || []).map(String) });
}
function photo(x, y, w, h, query, caption, o) {
  o = o || {};
  return __m({ do: 'photo', at: [x, y], w: w, h: h, query: String(query == null ? '' : query),
               caption: String(caption == null ? '' : caption), tilt: o.tilt !== false });
}
function tie(from, to, o) {
  o = o || {};
  return __m({ do: 'tie', from: from, to: to, bend: o.bend });
}
function source(x, y, domain, words, o) {
  o = o || {};
  return __m({ do: 'source', at: [x, y], domain: String(domain == null ? '' : domain),
               words: String(words == null ? '' : words), size: o.size });
}

// ---- действия: кнопки продолжения диалога (как button()/askNext() оригинала)
// button(x, y, text, action): настоящая кнопка для вероятного СЛЕДУЮЩЕГО шага
// пользователя. action {ask: слова} — щёлкнул, и Clicky задал этот вопрос
// (как будто пользователь сам его сказал); {copy: текст} — в буфер обмена.
// Кнопка на рисунке — гелевая пилюля, клик по ней работает.
function button(x, y, str, action) {
  var t = String(str == null ? '' : str).trim();
  if (!t) return null;
  action = action && typeof action === 'object' ? action : {};
  var ask = String(action.ask != null ? action.ask : t).trim() || t;
  var kind = 'ask';
  if (action.copy != null) kind = 'copy';
  else if (action.open != null) kind = 'open';
  return __m({ do: 'button', at: [x, y], text: t.slice(0, 40), kind: kind,
               value: kind === 'ask' ? ask : String(action[kind] == null ? t : action[kind]) });
}
// askNext([[текст, вопрос], ...]): следующие шаги после ответа — до трёх
// пилюль; щёлкнул — и Clicky задал этот вопрос. Ровно как в оригинале.
function askNext(list) {
  var items = (Array.isArray(list) ? list : []).map(function (q) {
    if (Array.isArray(q)) return { text: String(q[0] || ''), ask: String(q[1] || q[0] || '') };
    if (q && typeof q === 'object') return { text: String(q.text || ''), ask: String(q.ask || q.text || '') };
    return { text: String(q || ''), ask: String(q || '') };
  }).filter(function (q) { return q.text; }).slice(0, 3);
  if (!items.length) return null;
  return __m({ do: 'asknext', items: items });
}
// nextQuestions([[текст, ...], ...]): пилюли по центру экрана, как финал тура.
function nextQuestions(list) {
  var items = (Array.isArray(list) ? list : []).map(function (q) {
    if (Array.isArray(q)) return { text: String(q[0] || ''), ask: String(q[1] || q[0] || '') };
    if (q && typeof q === 'object') return { text: String(q.text || ''), ask: String(q.ask || q.text || '') };
    return { text: String(q || ''), ask: String(q || '') };
  }).filter(function (q) { return q.text; }).slice(0, 6);
  if (!items.length) return null;
  return __m({ do: 'asknext', items: items, centered: true });
}

// ---- правки
function move(id, dx, dy) { return __m({ do: 'edit', op: 'move', id: id, dx: dx, dy: dy }); }
function moveTo(id, x, y) { return __m({ do: 'edit', op: 'moveTo', id: id, x: x, y: y }); }
function scale(id, k) { return __m({ do: 'edit', op: 'scale', id: id, k: k }); }
function recolor(id, c) { return __m({ do: 'edit', op: 'recolor', id: id, color: (c && typeof c === 'object') ? c.color : c }); }
function erase(id) { return __m({ do: 'edit', op: 'erase', id: id }); }
function startOver() { return __m({ do: 'edit', op: 'startOver' }); }
function step(n) { return __m({ do: 'edit', op: 'step', n: n }); }

// ---- 3D: figure(x, y, w, h, o) — сцена с частями (как в оригинале)
var __figureCount = 0, __partCount = 0;
function figure(x, y, w, h, o) {
  o = o || {};
  if (x && typeof x === 'object' && !Array.isArray(x)) { o = x; x = round(W * 0.5); y = round(H * 0.14); w = round(min(620, W * 0.44)); h = round(min(480, H * 0.66)); }
  var sid = 'st' + (++__figureCount);
  __m({ do: 'stage3d', id: sid, at: [x, y], w: w, h: h, look: 'studio' });
  function part(kind, op) {
    op = op || {};
    var pid = sid + 'p' + (++__partCount);
    __m({ do: 'part3d', id: pid, stage: sid, kind: kind, params: op, name: op.name });
    var handle = { id: pid };
    handle.spin = function (so) { so = so || {}; __m({ do: 'motion3d', stage: sid, op: { target: pid, kind: 'spin', axis: so.axis || [0,1,0], period: so.period || 6 } }); return handle; };
    handle.bob = function (so) { so = so || {}; __m({ do: 'motion3d', stage: sid, op: { target: pid, kind: 'bob', axis: so.axis || [0,1,0], amount: so.amount || 0.1, period: so.period || 3 } }); return handle; };
    handle.pulse = function (so) { so = so || {}; __m({ do: 'motion3d', stage: sid, op: { target: pid, kind: 'pulse', amount: so.amount || 0.08, period: so.period || 1 } }); return handle; };
    return handle;
  }
  var f = { id: sid, kind: 'figure' };
  var kinds = ['box', 'cyl', 'cylinder', 'cone', 'tube', 'lathe', 'sphere',
               'torus', 'capsule', 'pipe', 'spring', 'gear', 'extrude', 'blob', 'poly'];
  for (var i = 0; i < kinds.length; i++) {
    (function (k) { f[k] = function (op) { return part(k === 'cylinder' ? 'cyl' : k, op); }; })(kinds[i]);
  }
  f.arrow = function (a, b) { return part('arrow', Array.isArray(a) ? Object.assign({}, b, { points: a }) : (a || {})); };
  f.surface = function (fn, op) { return part('surface', Object.assign({}, op || {}, { grid: fn })); };
  f.group = function (a, b) {
    var g = part('group', typeof a === 'function' ? (b || {}) : (a || {}));
    return g;
  };
  f.label = function (point, text, op) {
    op = op || {};
    var t = String(text == null ? '' : text).trim();
    if (!t) return null;
    var p = point && point.id ? null : (Array.isArray(point) ? point : [0, 0, 0]);
    return __m({ do: 'label3d', stage: sid, point: p, follow: point && point.id ? point.id : null,
                 text: t.slice(0, 60), side: op.side === 'left' || op.side === 'right' ? op.side : null,
                 size: op.size || 19, tone: op.tone });
  };
  f.readout = function (values) { return f; };
  f.tick = function (fn) { return { id: sid + 't' }; };
  return f;
}
// scene3d — то же самое, но «иллюстрированный» свет (как в оригинале)
function scene3d(x, y, w, h, o) {
  o = o || {};
  if (x && typeof x === 'object' && !Array.isArray(x)) { o = x; x = round(W * 0.5); y = round(H * 0.14); w = round(min(620, W * 0.44)); h = round(min(480, H * 0.66)); }
  var sid = 'sc' + (++__figureCount);
  __m({ do: 'stage3d', id: sid, at: [x, y], w: w, h: h });
  function part(kind, op) {
    op = op || {};
    var pid = sid + 'p' + (++__partCount);
    __m({ do: 'part3d', id: pid, stage: sid, kind: kind, params: op, name: op.name });
    return { id: pid };
  }
  var f = { id: sid, kind: 'scene' };
  var kinds = ['box', 'cyl', 'cylinder', 'cone', 'tube', 'lathe', 'sphere',
               'torus', 'capsule', 'pipe', 'spring', 'gear', 'extrude', 'blob', 'poly'];
  for (var i = 0; i < kinds.length; i++) {
    (function (k) { f[k] = function (op) { return part(k === 'cylinder' ? 'cyl' : k, op); }; })(kinds[i]);
  }
  f.arrow = function (a, b) { return part('arrow', Array.isArray(a) ? Object.assign({}, b, { points: a }) : (a || {})); };
  f.label = function (point, text, op) {
    op = op || {};
    var t = String(text == null ? '' : text).trim();
    if (!t) return null;
    var p = point && point.id ? null : (Array.isArray(point) ? point : [0, 0, 0]);
    return __m({ do: 'label3d', stage: sid, point: p, follow: point && point.id ? point.id : null,
                 text: t.slice(0, 60), side: op.side === 'left' || op.side === 'right' ? op.side : null,
                 size: op.size || 19, tone: op.tone });
  };
  return f;
}
"""

# ---------------------------------------------------------------------------


class JsDrawError(RuntimeError):
    pass


JS_BLOCK_RE = re.compile(r"```(?:js|javascript)\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_program(answer_text: str) -> str | None:
    """Достать JS-программу из ответа модели (```js-блок)."""
    match = JS_BLOCK_RE.search(answer_text or "")
    if match:
        return match.group(1).strip()
    return None


def strip_program(answer_text: str) -> str:
    """Текст ответа без JS-блока (это и озвучивается)."""
    return JS_BLOCK_RE.sub(" ", answer_text or "").strip()


class JsDrawingEngine:
    """Исполняет JS-программу рисовалки в QJSEngine, марки собирает в список."""

    def __init__(self, screen: tuple[float, float] = (1280.0, 800.0)):
        from PySide6.QtCore import QCoreApplication, QObject, Slot
        from PySide6.QtQml import QJSEngine

        self._QCoreApplication = QCoreApplication
        self._QObject = QObject
        self._Slot = Slot
        self._QJSEngine = QJSEngine

        # экземпляр QApplication/QCoreApplication уже может быть (оверлей);
        # QJSEngine требует QCoreApplication ДО своего создания — иначе крах
        # процесса (0xC0000005), а не исключение
        self._app = QCoreApplication.instance() or QCoreApplication([])
        self.screen = screen
        self.marks: list[dict] = []
        self.error: str | None = None
        self.warnings: list[str] = []
        self.says: list[str] = []
        self._engine = QJSEngine()
        self._sink = None  # ссылка живёт в self — GC её не съест
        self._install_bridge()

    # ------------------------------------------------------------------ мост

    def _install_bridge(self) -> None:
        Slot = self._Slot
        QObject = self._QObject
        engine = self._engine
        marks = self.marks

        class Sink(QObject):
            @Slot(str)
            def mark(self, payload: str) -> None:
                try:
                    record = json.loads(payload)
                except json.JSONDecodeError:
                    return
                # say-строки идут отдельным списком (пейсинг речи)
                if record.get("do") == "say":
                    self_text = str(record.get("text") or "").strip()
                    if self_text:
                        marks.append(record)
                    return
                marks.append(record)

        self._sink = Sink()
        engine.globalObject().setProperty("__sink", engine.newQObject(self._sink))
        engine.globalObject().setProperty("__W", float(self.screen[0]))
        engine.globalObject().setProperty("__H", float(self.screen[1]))
        result = engine.evaluate(PIECES_JS)
        if result.isError():
            raise JsDrawError(f"pieces не загрузились: {result.toString()}")

    # ------------------------------------------------------------- программа

    def run(self, code: str) -> list[dict]:
        """Исполнить программу модели; вернуть марки. Ошибка — не падение:
        возвращаются марки до ошибки, ошибка в self.error (как в оригинале).
        """
        self.marks.clear()
        self.says.clear()
        self.error = None
        if not (code or "").strip():
            return []
        # QJSEngine V4 не даёт with(api): const/let на верхнем уровне → var,
        # как transform() в оригинале (wholeProgram), и запуск через
        # Function-обёртку, чтобы определения внутри тоже были видны.
        body = re.sub(r"^\s*(const|let)\s+", "var ", code, flags=re.MULTILINE)
        wrapper = "(function() {\n" + body + "\n})"
        result = self._engine.evaluate(wrapper)
        if result.isError():
            self.error = result.toString()
            return self.marks
        call = result.call([])
        if call.isError():
            self.error = call.toString()
        self.says = [str(m.get("text") or "")
                     for m in self.marks if m.get("do") == "say"]
        return self.marks


def run_drawing_program(code: str,
                        screen: tuple[float, float] = (1280.0, 800.0)
                        ) -> tuple[list[dict], list[str], str | None]:
    """Прогнать программу: (марки, say-строки, ошибка|None)."""
    engine = JsDrawingEngine(screen)
    marks = engine.run(code)
    return marks, engine.says, engine.error
