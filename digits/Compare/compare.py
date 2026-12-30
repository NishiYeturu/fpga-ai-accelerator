"""Compare two digit models on one blind round or replay a saved round."""
import argparse
import json
from contextlib import nullcontext
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox

import blind
from blind import INK, MUTED, PAPER, RED, TEAL, WHITE, button, label
from digits import simulate
import pair


class CompareRound(blind.Round):
    """Reuse the original prompt order, controls and stroke normalization."""

    def __init__(self, root, classify, mode, replay=None):
        super().__init__(root, classify, mode)
        root.title("Basys 3  /  Compare handwriting models")
        if replay is not None:
            self.order, self.images, self.source = replay
            self.score()

    def new(self):
        self.source = None
        self.original_results = self.augmented_results = None
        super().new()

    def score(self):
        self.phase = "scoring"
        self.header()
        label(self.frame, "Checking both models…", 18, INK, True).pack(pady=26, padx=40)
        self.root.update_idletasks()
        try:
            first, second = self.classify(self.images)
            # No target labels enter the classifier. Reveal only a complete pair.
            self.original_results, self.augmented_results = (
                blind.grade(self.order, self.images, first),
                blind.grade(self.order, self.images, second),
            )
        except (ValueError, OSError) as exc:
            self.phase = "retry"
            self.header()
            label(self.frame, "All ten drawings kept", 18, INK, True).pack(pady=(16, 6))
            label(self.frame, str(exc), 10, RED, wraplength=420).pack(pady=6)
            if self.mode != "Offline simulation":
                label(self.frame, "Check the board and close other serial apps.", 10, MUTED).pack()
            self.submit = button(self.frame, "Retry  (Enter)", self.next_digit, True)
            self.submit.pack(pady=14)
            return
        self.phase = "done"
        self.show_results()

    def show_results(self):
        self.header()
        models = (("Original", self.original_results), ("Augmented", self.augmented_results))
        totals = tk.Frame(self.frame, bg=PAPER)
        totals.pack(fill="x", pady=(12, 8))
        for name, results in models:
            count = sum(row["correct"] for row in results)
            box = tk.Frame(totals, bg=WHITE, pady=6)
            box.pack(side="left", fill="x", expand=True, padx=3)
            label(box, name, 11, MUTED, True).pack()
            label(box, f"{count} of 10 correct", 16, INK, True).pack()
        if self.source is not None:
            label(self.frame, f"Replayed {self.source.name}", 9, MUTED,
                  wraplength=540).pack(anchor="w", pady=(0, 5))
        label(self.frame, "Both models saw the same 8 × 8 inputs. A red × marks a miss.",
              10, MUTED).pack(anchor="w", pady=(0, 6))
        grid = tk.Frame(self.frame, bg=PAPER)
        grid.pack()
        for digit, index in enumerate(sorted(range(10), key=self.order.__getitem__)):
            tile = tk.Frame(grid, bg=WHITE, padx=8, pady=8)
            tile.grid(row=digit // 5, column=digit % 5, padx=3, pady=4, sticky="nsew")
            thumb = tk.Canvas(tile, width=80, height=80, bg=INK, highlightthickness=0)
            thumb.pack()
            for j, val in enumerate(self.images[index]):
                x, y = (j % 8) * 10, (j // 8) * 10
                shade = "#%02x%02x%02x" % ((round(255 * val / 16),) * 3)
                thumb.create_rectangle(x, y, x + 10, y + 10, fill=shade, outline="")
            label(tile, f"Target {digit}", 11, INK, True).pack(pady=(4, 2))
            for name, results in models:
                result = results[index]
                correct = result["correct"]
                row = tk.Frame(tile, bg=WHITE)
                row.pack(fill="x")
                label(row, name, 9, MUTED).pack(side="left")
                mark = " " if correct else "×"
                label(row, f" {mark} {result['prediction']}", 10, TEAL if correct else RED,
                      True, width=4, anchor="e").pack(side="right")
        actions = tk.Frame(self.frame, bg=PAPER)
        actions.pack(fill="x", pady=(12, 0))
        self.save_button = button(actions, "Save locally", self.save)
        self.save_button.pack(side="left")
        button(actions, "New round", self.new, True).pack(side="right")
        self.note = label(self.frame, "Optional save includes the ten grids, targets and both sets of scores.",
                          9, MUTED, wraplength=540)
        self.note.pack(anchor="w", pady=(8, 0))

    def save(self):
        try:
            path = pair.save_pair(self.original_results, self.augmented_results, self.mode)
        except (ValueError, OSError) as exc:
            messagebox.showerror("Could not save", str(exc), parent=self.root)
            return
        self.save_button.configure(state="disabled", text="Saved")
        self.note.configure(text=f"Saved beside the launcher as {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--offline", action="store_true", help="simulate both models without hardware")
    choice.add_argument("--port", type=str.upper, help="specific Windows serial port, e.g. COM3")
    choice.add_argument("--list", action="store_true", help="list ports without opening any")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--replay", action="store_true", help="rescore the latest saved handwriting round")
    action.add_argument("--draw", action="store_true", help="try just the augmented model on the pad")
    parser.add_argument("--file", type=Path, help="replay this handwriting JSON instead of the latest")
    args = parser.parse_args()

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

    if args.draw:
        from digits import infer, check_trace
        from draw_ui import run
        model = json.loads((pair.ROOT / "augmented.json").read_text(encoding="utf-8"))

        def predict(pixels):
            with link() as exchange:
                scores, trace, _ = infer([pixels], model, exchange)
                check_trace(trace)
            return scores[0]

        run(predict, [], f"Augmented  /  {mode}")
        return

    def classify(images):
        with link() as exchange:
            return pair.run_pair(images, exchange)

    replay = pair.load_round(args.file) if args.replay or args.file else None
    if replay:
        print("Replaying", replay[2])
    root = tk.Tk()
    CompareRound(root, classify, mode, replay)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, tk.TclError) as exc:
        print("STOP -", exc, file=sys.stderr)
        sys.exit(1)
