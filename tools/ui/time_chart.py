"""Draws the chart "How long the AI works for one class" for the README (docs/img/<lang>-time[-dark].svg) from the times measured
in docs/model-tests.md. Only the AI's time: the teacher's time was never measured. Not part of the app.
    python tools/ui/time_chart.py"""
from pathlib import Path

PUPILS, PAGES, TASKS = 25, 2, 2
# seconds per page and per assessed task, docs/model-tests.md: "Magnitude mit weniger Grafikspeicher",
# "KI-Motoren im Vergleich" and "Kleine Modelle für 8 GB"
SETUPS = [("magnitude", 23, 30), ("magnitude8", 31, 36), ("ollama", 39, 295), ("small", 210, 66)]  # small: 55–77 s, the middle
WORDS = {
    "en": {"title": "How long the AI works for one class", "read": "Reading", "assess": "Assessing",
           "sub": f"{PUPILS} pupils, {PAGES} pages and {TASKS} tasks each · calculated from measured times",
           "magnitude": ("Graphics card, 16 GB", "Magnitude"), "ollama": ("Graphics card, 16 GB", "Ollama, large model"),
           "magnitude8": ("Graphics card, 8 GB", "Magnitude · simulated"),
           "small": ("8 GB of memory, no graphics card", "Ollama, small model · simulated"), "h": "h", "min": "min"},
    "de": {"title": "So lange arbeitet die KI für eine Klasse", "read": "Lesen", "assess": "Bewerten",
           "sub": f"{PUPILS} Personen, je {PAGES} Seiten und {TASKS} Aufgaben · berechnet aus gemessenen Zeiten",
           "magnitude": ("Grafikkarte, 16 GB", "Magnitude"), "ollama": ("Grafikkarte, 16 GB", "Ollama, großes Modell"),
           "magnitude8": ("Grafikkarte, 8 GB", "Magnitude · nachgestellt"),
           "small": ("8 GB Speicher, keine Grafikkarte", "Ollama, kleines Modell · nachgestellt"), "h": "Std.", "min": "Min."},
}
THEMES = {"": ("#ffffff", "#191919", "#666666", "#e4e4e4", "#257de0", "#f47230"),
          "-dark": ("#0d1117", "#efefef", "#9c9c9c", "#30363d", "#338ced", "#e76624")}
LEFT, WIDTH, TOP, ROW, BAR, HOURS = 270, 520, 104, 58, 22, 5


def duration(minutes: float, w: dict) -> str:
    h, m = divmod(round(minutes), 60)
    return " ".join([f"{h} {w['h']}"] * bool(h) + [f"{m} {w['min']}"] * bool(m))


def chart(lang: str, theme: str) -> str:
    w, (surface, ink, soft, grid, blue, orange) = WORDS[lang], THEMES[theme]
    x = lambda minutes: LEFT + minutes / (HOURS * 60) * WIDTH  # noqa: E731
    end = TOP + ROW * len(SETUPS)
    out = [f'<text x="24" y="34" font-size="18" font-weight="600" fill="{ink}">{w["title"]}</text>',
           f'<text x="24" y="56" font-size="13" fill="{soft}">{w["sub"]}</text>']
    for i, (key, color) in enumerate((("read", blue), ("assess", orange))):
        out.append(f'<rect x="{LEFT + i * 100}" y="72" width="12" height="12" rx="3" fill="{color}"/>'
                   f'<text x="{LEFT + i * 100 + 18}" y="83" font-size="13" fill="{ink}">{w[key]}</text>')
    for h in range(HOURS + 1):
        out.append(f'<line x1="{x(h * 60)}" y1="{TOP}" x2="{x(h * 60)}" y2="{end}" stroke="{grid}"/>'
                   f'<text x="{x(h * 60)}" y="{end + 20}" font-size="12" text-anchor="middle" fill="{soft}">{h} {w["h"]}</text>')
    spoken = []
    for i, (key, page, task) in enumerate(SETUPS):
        read, assess = PUPILS * PAGES * page / 60, PUPILS * TASKS * task / 60
        y, x1, x2, x3 = TOP + i * ROW + (ROW - BAR) / 2, x(0), x(read), x(read + assess)
        name, more = w[key]
        out += [f'<text x="24" y="{y + 9}" font-size="14" fill="{ink}">{name}</text>',
                f'<text x="24" y="{y + 26}" font-size="12" fill="{soft}">{more}</text>',
                f'<rect x="{x1}" y="{y}" width="{x2 - x1 - 1:.1f}" height="{BAR}" fill="{blue}"/>',
                f'<path d="M{x2 + 1:.1f} {y}H{x3 - 4:.1f}a4 4 0 0 1 4 4v{BAR - 8}a4 4 0 0 1 -4 4H{x2 + 1:.1f}z" fill="{orange}"/>',
                f'<text x="{x3 + 8:.1f}" y="{y + 16}" font-size="14" font-weight="600" fill="{ink}">{duration(read + assess, w)}</text>']
        spoken.append(f"{name}, {more}: {duration(read + assess, w)} ({w['read']} {duration(read, w)}, {w['assess']} {duration(assess, w)})")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 {end + 36}" role="img" '
            f'font-family="system-ui, -apple-system, Segoe UI, sans-serif"><title>{w["title"]}</title><desc>{"; ".join(spoken)}</desc>'
            f'<rect width="900" height="{end + 36}" rx="8" fill="{surface}"/>{"".join(out)}</svg>\n')


if __name__ == "__main__":
    for lang in WORDS:
        for theme in THEMES:
            (Path(__file__).resolve().parents[2] / "docs" / "img" / f"{lang}-time{theme}.svg").write_text(chart(lang, theme), encoding="utf-8")
