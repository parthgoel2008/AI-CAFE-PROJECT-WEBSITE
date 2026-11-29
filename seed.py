"""Turns the menu from the original Pine & Pour page into one row per item with its own price.

Most categories already carry a price per dish or one price for the whole category.
A few categories listed tiers (for example "Hot ₹280 · Iced ₹340"). For those, the
tier is assigned from the dish name by the rules below. Check them in Admin > Menu.
"""
import json, os, re

HERE = os.path.dirname(__file__)

def _first(note):
    m = re.search(r"₹\s*([\d,]+)", note)
    return int(m.group(1).replace(",", "")) if m else 0

def _has(name, *words):
    return any(w.lower() in name.lower() for w in words)

def coffee(name, i, names):
    if _has(name, "iced", "cold brew", "coffee tonic"):
        return 340
    if i >= names.index("Spanish Latte"):
        return 420
    return 280

def tea(name, *_):
    if _has(name, "iced", "kahwa", "saffron", "jasmine", "oolong", "white tea", "pink tea", "rose"):
        return 320
    return 240

def pastries(name, *_):
    return 380 if _has(name, "cake", "tart", "pie", "slice", "mousse") else 280

def scoops(name, *_):
    return 180 if _has(name, "scoop") else 420

def trad_bfast(name, *_):
    return 320 if _has(name, "poori", "puri", "bhature", "kachori", "kulcha") else 260

def regional(name, *_):
    return 340 if _has(name, "appam", "puttu", "misal", "pav bhaji") else 280

def bakery(name, *_):
    return 320 if _has(name, "croissant", "bagel", "focaccia", "pita") else 220

def continental(name, *_):
    if _has(name, "platter"):
        return 520
    if _has(name, "pancake", "waffle"):
        return 380
    return 320

def pizza_toast(name, *_):
    return 520 if _has(name, "pizza") else 320

RULES = {
    "Coffee": coffee, "Tea": tea, "Pastries & Dessert Cakes": pastries,
    "Ice Cream Scoops & Sundaes": scoops, "Traditional Indian Breakfast": trad_bfast,
    "Indian Regional Breakfast": regional, "Bread, Bun & Bakery Breakfast": bakery,
    "Continental Breakfast": continental, "Pizza & Open Toast": pizza_toast,
}

def build_rows():
    M = json.load(open(os.path.join(HERE, "data", "menu.json"), encoding="utf8"))
    rows = []  # collection, category, note, name, description, price
    for coll, cats in M.items():
        for cat, note, body in cats:
            if "~" in body:
                for part in body.split(";"):
                    bits = part.strip().split("~")
                    desc = bits[2] if len(bits) > 2 else ""
                    rows.append((coll, cat, note, bits[0].strip(), desc, int(bits[1])))
            elif "|" in body:  # Customise Your Ice Cream
                groups = {}
                for g in body.split("|"):
                    if ":" in g:
                        k, v = g.split(":", 1)
                        groups[k.strip()] = [x.strip() for x in v.split(",")]
                serving = "Serving: " + ", ".join(groups.get("Serving", [])) + ". Size: " + ", ".join(groups.get("Size", [])) + ". Tell us your choice in the order note."
                for k in ("Base", "Premium base"):
                    for b in groups.get(k, []):
                        rows.append((coll, cat, note, f"Build your own: {b}", serving, 360))
                for k in ("Toppings", "Crunch", "Fruit", "Sauces", "Add-ons"):
                    for a in groups.get(k, []):
                        label = "Add-on" if k == "Add-ons" else f"Add-on ({k.rstrip('s').lower()})"
                        rows.append((coll, cat, note, f"{label}: {a}", "", 60))
            else:
                names = [x.strip() for x in body.split(",")]
                rule = RULES.get(cat)
                for i, n in enumerate(names):
                    price = rule(n, i, names) if rule else _first(note)
                    rows.append((coll, cat, note, n, "", price))
    return rows

if __name__ == "__main__":
    r = build_rows()
    print(len(r), "items;", sum(1 for x in r if x[5] == 0), "with zero price")
