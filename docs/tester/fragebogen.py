"""Der Fragebogen für Tester:innen (#5) als ausfüllbares PDF: python docs/tester/fragebogen.py (braucht reportlab und pypdf)."""
import pathlib

from pypdf import PdfWriter
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

OUT = pathlib.Path(__file__).with_name("PenPal-Fragebogen.pdf")
for name, file in (("N", "NotoSans-Regular.ttf"), ("B", "NotoSans-Bold.ttf")):
    pdfmetrics.registerFont(TTFont(name, f"/usr/share/fonts/noto/{file}"))
INK, MUTED, LINE, BLUE, ROW = map(HexColor, ("#111111", "#555555", "#9AA0A6", "#2F6BFF", "#F4F5F7"))
W, H = A4
L, R = 48, W - 48
c = canvas.Canvas(str(OUT), pagesize=A4)
c.setTitle("PenPal – Fragebogen für Tester:innen")
c.setAuthor("PenPal")
form = c.acroForm
y = H - 44


def text(x, yy, s, font="N", size=10, color=INK):
    c.setFont(font, size)
    c.setFillColor(color)
    c.drawString(x, yy, s)


def question(n, s, hint=""):
    global y
    y -= 27
    text(L, y, f"{n}", "B", 11.5, BLUE)
    text(L + 18, y, s, "B", 11.5)
    if hint:
        text(L + 18 + pdfmetrics.stringWidth(s, "B", 11.5) + 8, y, hint, "N", 9, MUTED)
    y -= 8


def field(name, tip, height, x=L, width=R - L, yy=None):
    """A box to type or write in; without yy below the last line."""
    global y
    if yy is None:
        y -= height
        yy = y
    form.textfield(name=name, tooltip=tip, x=x, y=yy, width=width, height=height, borderWidth=.75, borderColor=LINE, fillColor=white,
                   textColor=INK, fontName="Helvetica", fontSize=10, forceBorder=True, fieldFlags="multiline" if height > 24 else "", maxlen=4000)


def radio(group, value, tip, x, yy):
    form.radio(name=group, value=value, tooltip=tip, x=x, y=yy, size=13, buttonStyle="circle", shape="circle", selected=False, borderWidth=.9,
               borderColor=MUTED, fillColor=white, textColor=BLUE, forceBorder=True, fieldFlags="noToggleToOff radio")


def check(name, tip, x, yy):
    form.checkbox(name=name, tooltip=tip, x=x, y=yy, size=13, buttonStyle="check", borderWidth=.9, borderColor=MUTED, fillColor=white,
                  textColor=BLUE, forceBorder=True)


def choices(group, options, x, yy, step=None):
    for i, (value, label) in enumerate(options):
        radio(group, value, label, x, yy - 3)
        text(x + 18, yy, label, size=9.5)
        x += step or pdfmetrics.stringWidth(label, "N", 9.5) + 36


def grid(rows, cols, first, width):
    """One choice per row."""
    global y
    y -= 12
    for i, (_, label) in enumerate(cols):
        c.setFont("N", 8.5)
        c.setFillColor(MUTED)
        c.drawCentredString(first + i * width + width / 2, y, label)
    y -= 5
    for k, (group, label) in enumerate(rows):
        y -= 20
        if k % 2 == 0:
            c.setFillColor(ROW)
            c.rect(L, y, R - L, 20, stroke=0, fill=1)
        text(L + 6, y + 6, label, size=9.5)
        for i, (value, col) in enumerate(cols):
            radio(group, value, f"{label}: {col}", first + i * width + width / 2 - 6.5, y + 3.5)


# ---------------------------------------------------------------- page 1
c.setFillColor(INK)
c.roundRect(L, y - 18, 30, 30, 7, stroke=0, fill=1)
text(L + 9, y - 9, "P", "B", 17, white)
text(L + 42, y - 2, "Wie war dein Test mit PenPal?", "B", 18)
text(L + 42, y - 17, "Fragebogen für Kolleginnen und Kollegen · etwa 8 Minuten", size=9.5, color=MUTED)
y -= 38
intro = ("Deine Antworten entscheiden mit, was als Nächstes verbessert wird. Kritik hilft dabei am meisten. Fragen, zu denen dir nichts einfällt, "
         "lässt du einfach leer. Bitte keine Namen von Schülerinnen und Schülern eintragen. Ausfüllen, speichern und an die Person "
         "zurückgeben, von der du PenPal bekommen hast.")
for line in simpleSplit(intro, "N", 9.5, R - L):
    text(L, y, line, size=9.5)
    y -= 13.5
y += 8

question(1, "Womit hast du getestet?")
y -= 14
text(L, y, "Computer", size=9.5, color=MUTED)
choices("computer", (("windows", "Windows"), ("mac", "Mac"), ("linux", "Linux")), L + 74, y)
text(L + 318, y, "Fach", size=9.5, color=MUTED)
field("fach", "Fach und Klassenstufe", 18, L + 346, R - L - 346, y - 5)
y -= 23
text(L, y, "Arbeiten", size=9.5, color=MUTED)
choices("arbeiten", (("bis5", "1 bis 5"), ("bis20", "6 bis 20"), ("mehr", "mehr als 20"), ("keine", "nur umgesehen")), L + 74, y)

question(2, "Wie gut hat das geklappt?", "Ein Kreuz je Zeile")
grid((("g_einrichtung", "Installieren und Einrichten"), ("g_fotos", "Fotos aufnehmen und zuordnen"), ("g_lesen", "Handschrift lesen lassen"),
      ("g_horizont", "Erwartungshorizont anlegen"), ("g_bewerten", "Punktevorschläge der KI"), ("g_pruefen", "Vorschläge prüfen und ändern"),
      ("g_bogen", "Rückmeldebogen ausgeben")),
     (("sehr_gut", "sehr gut"), ("gut", "gut"), ("geht_so", "geht so"), ("schlecht", "schlecht"), ("nicht", "nicht probiert")), L + 196, 60.5)

question(3, "Wie sehr stimmst du zu?")
grid((("z_weg", "Ich wusste meistens, was als Nächstes zu tun ist."), ("z_urteil", "Die Punktevorschläge lagen nah an meinem Urteil."),
      ("z_kontrolle", "Ich hatte die Noten jederzeit selbst in der Hand."), ("z_zeit", "PenPal hat mir Zeit gespart.")),
     (("ja", "ja"), ("eher_ja", "eher ja"), ("eher_nein", "eher nein"), ("nein", "nein")), L + 270, 57)

question(4, "Was fandest du gut?", "Was soll auf jeden Fall so bleiben?")
field("gut", "Was fandest du gut?", 98)
question(5, "Was fandest du noch nicht gut?", "Was war umständlich, unklar oder hat gestört?")
field("nicht_gut", "Was fandest du noch nicht gut?", 98)
text(L, 26, "PenPal – Fragebogen für Tester:innen", size=8, color=MUTED)
c.drawRightString(R, 26, "Seite 1 von 2")
c.showPage()

# ---------------------------------------------------------------- page 2
y = H - 30
question(6, "Über welche Fehler bist du gestolpert?", "Stichworte reichen")
y -= 12
a, b = (R - L) * .36, (R - L) * .64
text(L, y, "Was wolltest du tun?", size=8.5, color=MUTED)
text(L + a + 8, y, "Was ist stattdessen passiert? (Wortlaut der Meldung, falls es eine gab)", size=8.5, color=MUTED)
for i in (1, 2, 3):
    y -= 50
    field(f"fehler{i}_ziel", f"Fehler {i}: Was wolltest du tun?", 44, L, a, y)
    field(f"fehler{i}_was", f"Fehler {i}: Was ist stattdessen passiert?", 44, L + a + 8, b - 8, y)
    y -= 17
    text(L, y, "Wie schlimm?", size=9, color=MUTED)
    choices(f"fehler{i}_schwere", (("klein", "Kleinigkeit"), ("laestig", "lästig"), ("stopp", "ich kam nicht weiter")), L + a + 8, y)
    y -= 4

question(7, "Was würde PenPal für dich nützlicher machen?", "Höchstens drei Kreuze")
WISHES = (("w_tempo", "schneller arbeiten"), ("w_lesen", "Handschrift genauer lesen"), ("w_punkte", "treffendere Punktevorschläge"),
          ("w_einrichtung", "einfacher einrichten"), ("w_weniger", "weniger Schritte und Klicks"), ("w_hilfe", "bessere Erklärungen"),
          ("w_faecher", "weitere Fächer und Lehrpläne"), ("w_handy", "am Handy oder Tablet nutzen"), ("w_bogen", "Bogen besser anpassen"))
col = (R - L) / 3
for i, (name, label) in enumerate(WISHES):
    if i % 3 == 0:
        y -= 20
    check(name, label, L + i % 3 * col, y - 3)
    text(L + i % 3 * col + 18, y, label, size=9.5)
y -= 24
text(L, y, "etwas anderes:", size=9.5)
field("w_anderes", "Anderer Wunsch", 18, L + 78, R - L - 78, y - 5)

question(8, "Was müsste sich ändern, damit du PenPal im Alltag benutzt?")
field("alltag", "Was müsste sich ändern, damit du PenPal im Alltag benutzt?", 98)

question(9, "Würdest du deine nächste Klassenarbeit mit PenPal bewerten?")
y -= 14
choices("naechste", (("ja", "ja"), ("teilweise", "ja, einen Teil davon"), ("spaeter", "erst, wenn sich etwas ändert"), ("nein", "nein")), L, y)

question(10, "Was möchtest du noch sagen?")
field("sonst", "Was möchtest du noch sagen?", 72)

y -= 22
text(L, y, "Darf ich nachfragen? Dann trag hier deinen Namen ein (freiwillig):", size=9.5)
field("name", "Name, freiwillig", 18, L + 306, R - L - 306, y - 5)
y -= 26
text(L, y, "Danke für deine Zeit!", "B", 11.5)
text(L, 26, "PenPal – Fragebogen für Tester:innen", size=8, color=MUTED)
c.drawRightString(R, 26, "Seite 2 von 2")
assert y > 40, f"page 2 is too full ({y:.0f})"
c.save()

# reportlab draws a second, shifted circle into every radio button: plain ones instead
k = .5523


def disc(m, r):
    return (f"{m + r} {m} m {m + r} {m + k * r:.3f} {m + k * r:.3f} {m + r} {m} {m + r} c {m - k * r:.3f} {m + r} {m - r} {m + k * r:.3f} {m - r} {m} c "
            f"{m - r} {m - k * r:.3f} {m - k * r:.3f} {m - r} {m} {m - r} c {m + k * r:.3f} {m - r} {m + r} {m - k * r:.3f} {m + r} {m} c h")


w = PdfWriter(clone_from=str(OUT))
for page in w.pages:
    for a in page["/Annots"]:
        a = a.get_object()
        if "/Parent" not in a:
            continue
        for look in ("/N", "/D"):
            for state, stream in a["/AP"].get(look, {}).items():
                dot = "" if state == "/Off" else f" 0.184 0.42 1 rg {disc(6.5, 3)} f"
                stream.get_object().set_data(f"q 1 g 0.333 G 0.9 w {disc(6.5, 5.8)} B{dot} Q".encode())
w.write(str(OUT))
print(OUT)
