"""Optional Tk drawing demo. The calling program supplies the classifier."""

from math import ceil, floor


def normalize_strokes(strokes):
    """Rasterize lists of (x, y) pen positions to 64 row-major integers, 0..16.

    Each output pixel counts inked subpixels in a 4 x 4 square, like the UCI
    digits data. The pen width is fixed in normalized coordinates so that
    small and large versions of the same handwriting produce the same image.
    """
    points = [point for stroke in strokes for point in stroke]
    if not points:
        return [0] * 64
    xs, ys = zip(*points)
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    if not (w or h):
        return [0] * 64

    # Fit the pen centerline inside 4.8 x 6.8 cells, preserving aspect ratio.
    # Round caps add about 1.4 cells. Leave the outer columns nearly empty.
    scale = 4 / max(w / 4.8, h / 6.8)
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    radius = 2.85
    ink = bytearray(32 * 32)
    for stroke in strokes:
        path = [(16 + (x - cx) * scale, 16 + (y - cy) * scale)
                for x, y in stroke]
        for (ax, ay), (bx, by) in zip(path, path[1:] or path):
            dx, dy = bx - ax, by - ay
            length_sq = dx * dx + dy * dy
            # Fill a capsule around each segment. Union avoids double counting
            # both overlapping strokes and densely sampled portions of a line.
            left = max(0, floor(min(ax, bx) - radius))
            right = min(32, ceil(max(ax, bx) + radius))
            top = max(0, floor(min(ay, by) - radius))
            bottom = min(32, ceil(max(ay, by) + radius))
            for y in range(top, bottom):
                for x in range(left, right):
                    u, v = x + 0.5 - ax, y + 0.5 - ay
                    t = (u * dx + v * dy) / length_sq if length_sq else 0
                    t = max(0, min(t, 1))
                    if (u - t * dx)**2 + (v - t * dy)**2 <= radius**2:
                        ink[y * 32 + x] = 1
    pixels = [0] * 64
    for index, value in enumerate(ink):
        pixels[(index // 128) * 8 + (index % 32) // 4] += value
    return pixels


def run(predict, examples, mode):
    """Open the demo. predict(pixels) returns raw signed scores for digits 0..9."""
    import tkinter as tk
    from tkinter import messagebox

    bg, text, muted = "#f4f6fa", "#172943", "#4f6176"
    accent, dark, white = "#006b60", "#122238", "#ffffff"
    size, cell = 320, 25
    root = tk.Tk()
    root.title("Digit classifier")
    root.configure(bg=bg, padx=24, pady=18)
    root.resizable(False, False)

    def label(parent, caption, points=10, color=text, weight="normal", **kwargs):
        return tk.Label(parent, text=caption, bg=bg, fg=color,
                        font=("Segoe UI", points, weight), padx=0, pady=0, **kwargs)

    def button(parent, caption, action, primary=False):
        return tk.Button(parent, text=caption, command=action, relief="flat",
                         font=("Segoe UI", 10, "bold"), cursor="hand2",
                         bg=accent if primary else "#dfe7f0",
                         fg=white if primary else text,
                         activebackground="#00564c" if primary else "#cddae8",
                         activeforeground=white if primary else text,
                         disabledforeground="#9aaabb", padx=10, pady=6, bd=0)

    label(root, "Digit classifier", 18, text, "bold").grid(row=0, column=0, sticky="w")
    label(root, mode, 10, accent, "bold").grid(row=0, column=1, sticky="e")
    label(root, "Draw one tall digit or load a test example.", 10, muted).grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(2, 16))
    source = label(root, "", 10, text, "bold")
    source.grid(row=2, column=0, sticky="w", pady=(0, 6))
    label(root, "8 × 8 input    /    0–16", 10, text, "bold").grid(
        row=2, column=1, sticky="w", padx=(24, 0), pady=(0, 6))
    pad = tk.Canvas(root, width=size, height=size, bg=dark, cursor="crosshair",
                    highlightthickness=0, bd=0)
    pad.grid(row=3, column=0, sticky="nw")
    panel = tk.Frame(root, bg=bg)
    panel.grid(row=3, column=1, sticky="nsw", padx=(24, 0))
    preview = tk.Canvas(panel, width=8 * cell, height=8 * cell, bg="#364455",
                        highlightthickness=0, bd=0)
    preview.pack(anchor="w")
    label(panel, "Prediction", 10, muted, "bold").pack(anchor="w", pady=(10, 0))
    result = label(panel, "—", 27, accent, "bold")
    result.pack(anchor="w")
    score = label(panel, "", 10, muted)
    score.pack(anchor="w")
    actions = tk.Frame(root, bg=bg)
    actions.grid(row=4, column=0, sticky="ew", pady=(16, 0))

    strokes = []
    sample = -1
    pixels = [0] * 64
    palette = ["#%02x%02x%02x" % ((round(255 * i / 16),) * 3) for i in range(17)]

    def render(canvas, values, step, gap):
        canvas.delete("all")
        for i, value in enumerate(values):
            x, y = i % 8 * step, i // 8 * step
            canvas.create_rectangle(x, y, x + step - gap, y + step - gap,
                                    fill=palette[value], outline="")

    def update(values):
        nonlocal pixels
        pixels = values
        render(preview, pixels, cell, 1)
        result.config(text="—")
        score.config(text="")
        classify_button.config(state="normal" if any(pixels) else "disabled")

    def clear(event=None):
        strokes.clear()
        pad.delete("all")
        pad.create_text(size // 2, size // 2, text="Draw here", fill="#aebfd1",
                        font=("Segoe UI", 14), tags="hint")
        source.config(text="Drawing")
        update([0] * 64)

    def load_example():
        nonlocal sample
        sample = (sample + 1) % len(examples)
        values, digit = examples[sample]
        strokes.clear()
        source.config(text=f"Exact test example {sample + 1}   ·   Label {digit}")
        render(pad, values, size // 8, 0)
        update(list(values))

    def point(event):
        return tuple(max(0, min(size - 1, coord)) for coord in (event.x, event.y))

    def begin(event):
        if not strokes:
            pad.delete("all")  # Discard the example before starting fresh ink.
            update([0] * 64)
        source.config(text="Drawing")
        strokes.append([point(event)])
        result.config(text="—")
        score.config(text="")
        classify_button.config(state="disabled")
        drag(event)

    def drag(event):
        if not strokes:
            return
        start, end = strokes[-1][-1], point(event)
        if start != end:
            strokes[-1].append(end)
        # Soft edge for the large pad. The actual input uses area sampling.
        for width, color, layer in ((31, "#4c5a6c", "outer"),
                                    (29, "#acb4bd", "inner"), (27, white, "core")):
            pad.create_line(*start, *end, width=width, capstyle=tk.ROUND,
                            fill=color, tags=layer)
        pad.tag_lower("inner")
        pad.tag_lower("outer")

    def finish(event):
        if strokes:
            drag(event)
            update(normalize_strokes(strokes))

    def classify(event=None):
        if classify_button["state"] == "disabled":
            return
        result.config(text="…")
        score.config(text="")
        root.update_idletasks()
        try:
            logits = list(predict(pixels.copy()))
            if len(logits) != 10:
                raise ValueError("Expected ten classifier scores.")
            digit = max(range(10), key=logits.__getitem__)
            result.config(text=str(digit))
            score.config(text=f"Raw score  {logits[digit]:+d}")
        except Exception as exc:
            result.config(text="—")
            messagebox.showerror("Classification failed", str(exc), parent=root)

    button(actions, "Clear", clear).pack(side="left")
    if examples:
        button(actions, "Next example", load_example).pack(side="left", padx=(10, 0))
    classify_button = button(root, "Classify", classify, primary=True)
    classify_button.grid(row=4, column=1, sticky="ew", padx=(24, 0), pady=(16, 0))
    label(root, "Enter to classify    ·    Esc to clear", 9, muted).grid(
        row=5, column=0, columnspan=2, sticky="w", pady=(12, 0))
    pad.bind("<Button-1>", begin)
    pad.bind("<B1-Motion>", drag)
    pad.bind("<ButtonRelease-1>", finish)
    root.bind("<Return>", classify)
    root.bind("<Escape>", clear)
    clear()
    root.mainloop()
