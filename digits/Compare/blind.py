"""Ten handwritten digits in random order. Predict only after the last one."""
import argparse
from contextlib import nullcontext
from datetime import datetime
import json
from pathlib import Path
import random
import sys
import tkinter as tk
from tkinter import messagebox

from digits import check_trace, infer, simulate
from draw_ui import normalize_strokes

ROOT = Path(__file__).resolve().parent
WORDS = "zero one two three four five six seven eight nine".split()
INK, MUTED, PAPER = "#14233e", "#50657b", "#f3f6fa"
TEAL, RED, WHITE = "#006c60", "#a63322", "#ffffff"


def score_round(images, model, exchange):
    """Only pixels enter the model. Check all 80 products before revealing scores."""
    if not isinstance(images, (list, tuple)) or len(images) != 10:
        raise ValueError("Expected ten drawings.")
    for image in images:
        if (not isinstance(image, (list, tuple)) or len(image) != 64
                or any(type(v) is not int or not 0 <= v <= 16 for v in image)
                or not any(image)):
            raise ValueError("Expected a nonblank 8 x 8 drawing with levels 0 to 16.")
    scores = []
    for start in (0, 8):
        rows, trace, _ = infer([list(r) for r in images[start:start+8]], model, exchange)
        check_trace(trace)
        scores.extend(rows)
    return scores


def grade(order, images, scores):
    if sorted(order) != list(range(10)) or len(images) != 10 or len(scores) != 10:
        raise ValueError("A round needs one entry per digit.")
    results = []
    for label, pixels, row in zip(order, images, scores):
        if len(row) != 10:
            raise ValueError("Missing output score.")
        guess = max(range(10), key=row.__getitem__)
        results.append(dict(label=label, prediction=guess, correct=label == guess,
                            pixels=pixels, scores=row))
    return results


def save_round(results, mode, directory=ROOT):
    name = "handwriting_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json"
    path = directory / name
    with path.open("x", encoding="utf-8") as f:
        json.dump(dict(mode=mode, correct=sum(r["correct"] for r in results),
                       total=len(results), samples=results), f)
    return path


def label(parent, text, size=10, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                    fg=color, bg=parent["bg"], padx=0, pady=0, **kw)


def button(parent, text, action, primary=False):
    return tk.Button(parent, text=text, command=action, font=("Segoe UI", 10, "bold"),
                     fg=WHITE if primary else INK, bg=TEAL if primary else "#dfe8f1",
                     activebackground="#005349" if primary else "#d1dfec",
                     activeforeground=WHITE if primary else INK,
                     relief="flat", padx=16, pady=8, bd=0, cursor="hand2",
                     disabledforeground="#a3b5c6")


class Round:
    def __init__(self, root, classify, mode):
        self.root, self.classify, self.mode = root, classify, mode
        root.title("Basys 3  /  Handwriting test")
        root.configure(bg=PAPER)
        root.resizable(False, False)
        self.frame = tk.Frame(root, bg=PAPER, padx=22, pady=16)
        self.frame.pack()
        root.bind("<Return>", self.next_digit)
        root.bind("<Escape>", self.clear)
        self.new()

    def header(self):
        for widget in self.frame.winfo_children():
            widget.destroy()
        top = tk.Frame(self.frame, bg=PAPER)
        top.pack(fill="x")
        label(top, "HANDWRITING TEST", 9, MUTED, True).pack(side="left")
        label(top, self.mode, 9, TEAL, True).pack(side="right")

    def new(self):
        self.order = random.sample(range(10), 10)
        self.images, self.strokes = [], []
        self.phase = "drawing"
        self.header()
        self.progress = tk.Canvas(self.frame, width=430, height=5, bg=PAPER, highlightthickness=0)
        self.progress.pack(pady=(12, 8))
        line = tk.Frame(self.frame, bg=PAPER)
        line.pack(fill="x")
        self.prompt = label(line, "", 21, INK, True)
        self.prompt.pack(side="left")
        self.number = label(line, "", 11, MUTED, True)
        self.number.pack(side="right")
        label(self.frame, "Write naturally. You'll see all ten guesses at the end.",
              10, MUTED).pack(anchor="w", pady=(1, 12))
        self.pad = tk.Canvas(self.frame, width=320, height=320, bg=INK, bd=0,
                             highlightthickness=0, cursor="crosshair")
        self.pad.pack()
        self.pad.bind("<Button-1>", self.begin)
        self.pad.bind("<B1-Motion>", self.drag)
        self.pad.bind("<ButtonRelease-1>", self.finish)
        actions = tk.Frame(self.frame, bg=PAPER)
        actions.pack(fill="x", pady=(14, 0))
        self.erase = button(actions, "Clear  (Esc)", self.clear)
        self.erase.pack(side="left")
        self.submit = button(actions, "", self.next_digit, True)
        self.submit.pack(side="right")
        self.show_prompt()

    def show_prompt(self):
        i = len(self.images)
        self.prompt.configure(text="Draw " + WORDS[self.order[i]])
        self.number.configure(text=f"{i+1} of 10")
        self.submit.configure(text="Show results  (Enter)" if i == 9 else "Next  (Enter)")
        self.progress.delete("all")
        for j in range(10):
            color = TEAL if j < i else "#49a996" if j == i else "#d6e0e9"
            self.progress.create_rectangle(j*43, 0, j*43+39, 5, fill=color, outline="")
        self.clear()

    def clear(self, event=None):
        if self.phase != "drawing":
            return
        self.strokes.clear()
        self.drawing = False
        self.pixels = []
        self.pad.delete("all")
        self.submit.configure(state="disabled")

    @staticmethod
    def point(event):
        return tuple(min(319, max(0, v)) for v in (event.x, event.y))

    def begin(self, event):
        if self.phase == "drawing":
            self.drawing = True
            self.submit.configure(state="disabled")
            self.strokes.append([self.point(event)])
            self.drag(event)

    def drag(self, event):
        if self.phase != "drawing" or not self.drawing:
            return
        start, end = self.strokes[-1][-1], self.point(event)
        if start != end:
            self.strokes[-1].append(end)
        self.pad.create_line(*start, *end, fill=WHITE, width=27, capstyle=tk.ROUND)

    def finish(self, event):
        if self.phase != "drawing" or not self.drawing:
            return
        self.drag(event)
        self.drawing = False
        self.pixels = normalize_strokes(self.strokes)
        self.submit.configure(state="normal" if any(self.pixels) else "disabled")

    def next_digit(self, event=None):
        if self.phase == "retry":
            self.score()
        elif self.phase == "drawing" and not self.drawing and any(self.pixels):
            self.images.append(self.pixels.copy())
            if len(self.images) == 10:
                self.score()
            else:
                self.show_prompt()

    def score(self):
        self.phase = "scoring"
        self.prompt.configure(text="Checking all ten…")
        self.submit.configure(state="disabled")
        self.erase.configure(state="disabled")
        self.root.update_idletasks()
        try:
            scores = self.classify(self.images)
            self.results = grade(self.order, self.images, scores)
        except (ValueError, OSError) as exc:
            self.phase = "retry"
            self.prompt.configure(text="Drawings kept")
            self.submit.configure(text="Retry  (Enter)", state="normal")
            messagebox.showerror("Could not score this round",
                                 f"{exc}\n\nClose other serial apps, check the board, then retry.",
                                 parent=self.root)
            return
        self.phase = "done"
        self.show_results()

    def show_results(self):
        self.header()
        count = sum(r["correct"] for r in self.results)
        label(self.frame, f"{count} of 10 correct", 21, INK, True).pack(anchor="w", pady=(12, 2))
        label(self.frame, "Each tile shows the 8 × 8 input, the target and the prediction.",
              10, MUTED).pack(anchor="w", pady=(0, 10))
        grid = tk.Frame(self.frame, bg=PAPER)
        grid.pack()
        for i, row in enumerate(sorted(self.results, key=lambda r: r["label"])):
            box = tk.Frame(grid, bg=WHITE, padx=8, pady=8)
            box.grid(row=i//5, column=i%5, padx=3, pady=4, sticky="nsew")
            thumb = tk.Canvas(box, width=80, height=80, bg=INK, highlightthickness=0)
            thumb.pack()
            for j, val in enumerate(row["pixels"]):
                x, y = (j%8)*10, (j//8)*10
                shade = "#%02x%02x%02x" % ((round(255*val/16),)*3)
                thumb.create_rectangle(x, y, x+10, y+10, fill=shade, outline="")
            label(box, f"Target {row['label']}", 9, MUTED).pack(pady=(5, 0))
            label(box, f"Read {row['prediction']}", 11, TEAL if row["correct"] else RED, True).pack()
        actions = tk.Frame(self.frame, bg=PAPER)
        actions.pack(fill="x", pady=(12, 0))
        self.save_button = button(actions, "Save locally", self.save)
        self.save_button.pack(side="left")
        button(actions, "New round", self.new, True).pack(side="right")
        self.note = label(self.frame, "Optional save includes the 10 pixel grids, labels and scores.",
                          9, MUTED)
        self.note.pack(anchor="w", pady=(8, 0))

    def save(self):
        try:
            path = save_round(self.results, self.mode)
        except OSError as exc:
            messagebox.showerror("Could not save", str(exc), parent=self.root)
            return
        self.save_button.configure(state="disabled", text="Saved")
        self.note.configure(text=f"Saved beside the launcher as {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--offline", action="store_true")
    choice.add_argument("--port", type=str.upper)
    choice.add_argument("--list", action="store_true")
    args = parser.parse_args()
    model = json.loads((ROOT / "model.json").read_text(encoding="utf-8"))
    if args.offline:
        mode = "Offline simulation"
        def link():
            return nullcontext(simulate)
    else:
        if sys.platform != "win32":
            raise ValueError("Use Windows for the Basys 3 or pass --offline for a simulation.")
        from windows_uart import board_ports, session
        ports = board_ports()
        print("FTDI channel B ports:", ", ".join(ports) or "none")
        if args.list:
            return
        if not args.port and len(ports) != 1:
            raise ValueError("Connect one Basys 3 or specify a port with --port COM3.")
        port = args.port or ports[0]
        mode = f"Basys 3  /  {port}"
        def link():
            return session(port)

    def classify(images):
        with link() as exchange:
            return score_round(images, model, exchange)

    root = tk.Tk()
    Round(root, classify, mode)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, tk.TclError) as exc:
        print("STOP -", exc, file=sys.stderr)
        sys.exit(1)
