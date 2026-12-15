"""Starter data so recommendations work on day one. All of it is editable/deletable; nutrition numbers are
approximate (check the package — TJ's changes recipes), and restaurants should be verified (places close)."""
from __future__ import annotations

from . import db

PLACES = [
    # name, type, area, cuisine, price(1-3), address, tags
    ("Medici on 57th", "restaurant", "hyde_park", "american", 2, "1327 E 57th St", "burgers,pizza,brunch"),
    ("Valois Restaurant", "restaurant", "hyde_park", "diner", 1, "1518 E 53rd St", "breakfast,cafeteria,cheap"),
    ("Virtue Restaurant", "restaurant", "hyde_park", "southern", 3, "1462 E 53rd St", "southern,date night"),
    ("Ja' Grill", "restaurant", "hyde_park", "jamaican", 2, "1510 E 53rd St", "jamaican,jerk"),
    ("Shinju Sushi", "restaurant", "hyde_park", "sushi", 2, "1375 E 53rd St", "sushi,japanese"),
    ("Kikuya", "restaurant", "hyde_park", "japanese", 2, "1601 E 55th St", "sushi,japanese,ramen"),
    ("Snail Thai Cuisine", "restaurant", "hyde_park", "thai", 1, "1649 E 55th St", "thai,cheap"),
    ("Cedars Mediterranean Kitchen", "restaurant", "hyde_park", "mediterranean", 2, "1206 E 53rd St", "mediterranean,falafel"),
    ("Pizza Capri", "restaurant", "hyde_park", "pizza", 2, "1501 E 53rd St", "pizza,italian"),
    ("Piccolo Mondo", "restaurant", "hyde_park", "italian", 2, "1642 E 56th St", "italian,pasta"),
    ("Roti Modern Mediterranean", "restaurant", "hyde_park", "mediterranean", 1, "1400 E 53rd St", "mediterranean,bowls,high protein"),
    ("Peach's Restaurant", "restaurant", "bronzeville", "breakfast", 1, "4652 S King Dr", "breakfast,brunch,southern"),
    ("Au Cheval", "restaurant", "west_loop", "american", 2, "800 W Randolph St", "burgers,diner"),
    ("Girl & the Goat", "restaurant", "west_loop", "american", 3, "809 W Randolph St", "date night,small plates"),
    ("Time Out Market", "restaurant", "fulton_market", "food hall", 2, "916 W Fulton Market", "food hall,variety"),
    ("Revival Food Hall", "restaurant", "loop", "food hall", 1, "125 S Clark St", "food hall,lunch,variety"),
    ("Portillo's", "restaurant", "river_north", "hot dogs", 1, "100 W Ontario St", "chicago,hot dogs,italian beef"),
    ("Lou Malnati's", "restaurant", "south_loop", "pizza", 2, "805 S State St", "deep dish,pizza,chicago"),
    ("MingHin Cuisine", "restaurant", "chinatown", "chinese", 2, "2168 S Archer Ave", "dim sum,chinese"),
    ("Qing Xiang Yuan Dumplings", "restaurant", "chinatown", "chinese", 1, "2002 S Wentworth Ave", "dumplings,chinese,cheap"),
    ("Big Star", "restaurant", "wicker_park", "mexican", 1, "1531 N Damen Ave", "tacos,mexican"),
    ("Kasama", "restaurant", "wicker_park", "filipino", 2, "1001 N Winchester Ave", "filipino,bakery,brunch"),
    # activities
    ("First Ascent Block 37", "climbing", "loop", None, 2, "108 N State St", "climbing,bouldering"),
    ("First Ascent Avondale", "climbing", "logan_square", None, 2, "3516 N Spaulding Ave", "climbing,ropes,bouldering"),
    ("Movement Lincoln Park", "climbing", "lincoln_park", None, 2, "1460 N Dayton St", "climbing,bouldering,gym"),
    ("Brooklyn Boulders Chicago", "climbing", "west_loop", None, 2, "100 S Morgan St", "climbing,bouldering"),
    ("Ratner Athletics Center climbing wall", "climbing", "hyde_park", None, 1, "5530 S Ellis Ave", "climbing,gym,uchicago"),
    ("The Point (Promontory Point)", "park", "hyde_park", None, 0, "5491 S Shore Dr", "park,running,lake,beach"),
    ("Lakefront Trail", "park", "hyde_park", None, 0, "", "running,bike,lake"),
    ("Museum of Science and Industry", "museum", "hyde_park", None, 2, "5700 S DuSable Lake Shore Dr", "museum"),
    ("Art Institute of Chicago", "museum", "loop", None, 2, "111 S Michigan Ave", "museum,art"),
    ("Smart Museum of Art", "museum", "hyde_park", None, 0, "5550 S Greenwood Ave", "museum,art,free"),
    ("Doc Films", "cinema", "hyde_park", None, 1, "1212 E 59th St (Ida Noyes)", "movies,cinema"),
    ("Jazz Showcase", "music", "south_loop", None, 2, "806 S Plymouth Ct", "jazz,music,concert"),
    ("Robust Coffee Lounge", "cafe", "hyde_park", None, 1, "6300 S Woodlawn Ave", "coffee,study"),
    ("Plein Air Cafe", "cafe", "hyde_park", None, 1, "5751 S Woodlawn Ave", "coffee,study"),
]

# Trader Joe's (Hyde Park store: 1528 E 55th St). Per serving, approximate.
FOODS = [
    ("Mandarin Orange Chicken", "1 cup (~1/5 bag)", 320, 17, 1),
    ("Chicken Tikka Masala (frozen meal)", "1 tray", 360, 21, 1),
    ("Butter Chicken with Basmati Rice", "1 tray", 470, 22, 1),
    ("Chicken Gyoza Potstickers", "7 pieces", 200, 9, 1),
    ("Pork Gyoza Potstickers", "7 pieces", 230, 9, 1),
    ("Japanese Fried Rice", "1 cup", 210, 6, 1),
    ("Chicken Fried Rice", "1 cup", 250, 11, 1),
    ("Kung Pao Chicken", "1 cup", 290, 16, 1),
    ("Cauliflower Gnocchi", "1 cup", 140, 2, 1),
    ("Steamed Chicken Soup Dumplings", "5 pieces", 280, 13, 1),
    ("Chicken Shawarma Thighs", "4 oz cooked", 220, 23, 0),
    ("Just Grilled Chicken Strips", "3 oz", 100, 19, 0),
    ("Turkey Meatballs (frozen)", "4 meatballs", 200, 19, 1),
    ("Plain Nonfat Greek Yogurt", "3/4 cup", 100, 18, 0),
    ("Protein Patties / Hard-Boiled Eggs (2)", "2 eggs", 140, 12, 0),
    ("Organic Brown Rice (frozen pouch)", "1 cup", 220, 5, 1),
]

# Suggestions only (not staples) — tell the planner your real go-tos and they'll take over.
RECIPES = [
    ("Chicken shawarma rice bowl", 0, 650, 48, 25, "chicken,rice,high protein,tj"),
    ("Turkey chili", 0, 550, 42, 40, "turkey,beans,batch,high protein"),
    ("Salmon, rice & broccoli", 0, 620, 40, 25, "fish,rice,high protein"),
    ("Egg fried rice with chicken", 0, 600, 38, 20, "eggs,chicken,rice,quick"),
    ("Greek yogurt chicken wrap", 0, 520, 45, 15, "chicken,wrap,quick,high protein"),
    ("Beef & broccoli stir fry", 0, 640, 42, 25, "beef,stir fry,rice"),
]


def run(conn) -> None:
    if db.get_setting(conn, "seeded"):
        return
    conn.executemany("INSERT INTO places(name, type, area, cuisine, price, address, tags) VALUES (?,?,?,?,?,?,?)", PLACES)
    conn.executemany("INSERT INTO foods(name, brand, serving, calories, protein_g, frozen, approx) VALUES (?, \"Trader Joe's\", ?, ?, ?, ?, 1)",
                     FOODS)
    conn.executemany("INSERT INTO recipes(name, staple, calories, protein_g, time_min, tags) VALUES (?,?,?,?,?,?)", RECIPES)
    db.set_setting(conn, "seeded", True)
    conn.commit()


# ---------------------------------------------------------------- enrichment (runs every start, fills blanks only)

RECIPE_DETAILS = {
    "Chicken shawarma rice bowl": dict(
        main="chicken", servings=2, tags="quick,high protein,tj",
        ingredients="1 pack TJ's Chicken Shawarma Thighs (~1 lb)\n2 pouches TJ's frozen jasmine or basmati rice\n2 Persian cucumbers\n1 cup cherry tomatoes\n1/4 red onion\n1/2 lemon\nTJ's tzatziki (or Greek yogurt + garlic + lemon)\nPita, optional",
        steps="Cook the shawarma thighs in a hot skillet, 5–6 min per side, until 165°F. Rest 5 min, then slice.\nMicrowave the rice pouches (~3 min).\nChop cucumber, tomatoes and onion; toss with lemon juice and a pinch of salt.\nBuild bowls: rice, chicken, salad, a big spoon of tzatziki."),
    "Turkey chili": dict(
        main="turkey & pork", servings=4, tags="batch,high protein,freezes well",
        ingredients="1 lb ground turkey (93/7)\n1 onion, diced\n2 cloves garlic\n1 can black beans, drained\n1 can kidney beans, drained\n1 can (28 oz) crushed tomatoes\n1 cup frozen corn\n2 tbsp chili powder\n1 tsp cumin\n1 tsp smoked paprika\nSalt\nGreek yogurt + shredded cheddar to top",
        steps="Brown the turkey with the onion, ~8 min.\nAdd garlic and spices, stir 1 min.\nAdd tomatoes, beans and corn; simmer 25 min, stirring now and then.\nSalt to taste. Top with Greek yogurt and cheddar. Leftovers freeze well."),
    "Salmon, rice & broccoli": dict(
        main="fish", servings=2, tags="quick,high protein,sheet pan",
        ingredients="2 salmon fillets (~6 oz each)\n1 head broccoli (or a bag of TJ's frozen florets)\n1 tbsp olive oil\n2 tbsp soy sauce\n1 tbsp honey\n1 clove garlic, grated\n2 pouches TJ's frozen rice",
        steps="Heat the oven to 425°F.\nToss broccoli with oil and salt on a sheet pan; roast 10 min.\nMix soy, honey and garlic; brush on the salmon.\nAdd salmon to the pan and roast 10–12 min, until it flakes.\nServe over rice with the pan juices."),
    "Egg fried rice with chicken": dict(
        main="chicken", servings=2, tags="quick,leftovers",
        ingredients="2 cups day-old rice (or TJ's frozen rice)\n3 eggs\n1 cup TJ's Just Grilled chicken strips, chopped\n1 cup frozen peas & carrots\n2 green onions\n2 tbsp soy sauce\n1 tsp sesame oil\n1 tbsp neutral oil",
        steps="Scramble the eggs in oil until just set; move to a plate.\nStir-fry peas & carrots 2 min.\nAdd rice, press it flat and let it crisp 3–4 min.\nAdd chicken, soy sauce and the eggs; toss 1 min.\nFinish with sesame oil and green onions."),
    "Greek yogurt chicken wrap": dict(
        main="chicken", servings=1, tags="quick,no-cook,lunch,high protein",
        ingredients="1 large tortilla\n4 oz TJ's Just Grilled chicken strips\n1/4 cup plain Greek yogurt\n1 tsp lemon juice\nGarlic powder, salt, pepper\nHandful of spinach\nTomato and cucumber slices\nCrumbled feta",
        steps="Mix yogurt, lemon, garlic powder, salt and pepper.\nWarm the tortilla 20 s in a dry pan.\nSpread sauce; layer spinach, chicken, tomato, cucumber, feta.\nRoll tight and cut in half."),
    "Beef & broccoli stir fry": dict(
        main="beef", servings=2, tags="quick,high protein",
        ingredients="12 oz flank steak, sliced thin against the grain\n1 head broccoli, in florets\n3 tbsp soy sauce\n1 tbsp honey or brown sugar\n1 tbsp cornstarch\n2 cloves garlic\n1 tsp grated ginger\n1 tbsp neutral oil\nRice to serve",
        steps="Toss beef with 1 tbsp soy and the cornstarch.\nMix the remaining soy with honey and 1/4 cup water.\nSear beef in a very hot pan in batches, ~2 min; set aside.\nStir-fry broccoli with a splash of water, 3–4 min; add garlic and ginger.\nReturn the beef, pour in the sauce, toss 1–2 min until glossy. Serve over rice."),
}

FOOD_CATEGORY = [("frozen meal", ("orange chicken", "tikka", "butter chicken", "kung pao", "fried rice")),
                 ("dumplings & sides", ("gyoza", "dumpling", "gnocchi", "brown rice")),
                 ("protein", ("chicken", "turkey", "yogurt", "egg", "shawarma"))]


def food_category(name: str) -> str:
    n = name.lower()
    for cat, keys in FOOD_CATEGORY:
        if any(k in n for k in keys):
            return cat
    return "other"


# Verified Dec 2026 (official sites / Block Club / Yelp). name -> fixes. Applied once per place (when website is blank).
#   closed: hidden (active=0) with a note; rename: new name; others fill website/menu/address/tags/price.
PLACE_FIXES = {
    "Medici on 57th": dict(website="https://www.medici57.com/", menu_url="https://www.medici57.com/restaurant",
                           tags="american,pizza,burgers,bakery,brunch"),
    "Valois Restaurant": dict(website="https://valoisrestaurant.com/", menu_url="https://valoisrestaurant.com/menu/",
                              tags="breakfast,diner,cafeteria,cash only"),
    "Virtue Restaurant": dict(website="https://www.virtuerestaurant.com/", menu_url="https://www.virtuerestaurant.com/menus/",
                              tags="southern,date night,brunch"),
    "Ja' Grill": dict(closed="Closed Nov 2, 2026"),
    "Shinju Sushi": dict(website="http://www.shinjusushichicago.com/",
                         menu_url="https://order.online/store/shinju-sushi-25840784", tags="sushi,japanese,byob,all you can eat"),
    "Kikuya": dict(website="https://kikuyaonline.com/", menu_url="https://kikuyaonline.com/lunch.htm",
                   tags="japanese,sushi,takeout only", notes="Carry-out and delivery only; dining room closed."),
    "Snail Thai Cuisine": dict(website="https://www.snailthai.com/", menu_url="https://www.snailthai.com/snailmenu.pdf",
                               tags="thai,byob,cheap", notes="Closed Mondays."),
    "Cedars Mediterranean Kitchen": dict(website="https://www.eatcedars.com/", menu_url="https://www.eatcedars.com/menu",
                                         tags="mediterranean,middle eastern,halal,shawarma"),
    "Pizza Capri": dict(website="https://www.pizzacapri.com/", menu_url="https://hydepark.pizzacapri.com/",
                        tags="pizza,italian,pasta"),
    "Piccolo Mondo": dict(closed="Closed Nov 2022"),
    "Roti Modern Mediterranean": dict(website="https://roti.com/pages/location/hyde-park", menu_url="https://roti.com/pages/menu",
                                      address="1526 E 53rd St", tags="mediterranean,bowls,fast casual,high protein"),
    "Peach's Restaurant": dict(website="https://peachson47th.com/", tags="southern,breakfast,brunch",
                               menu_url="https://peachson47th.com/wp-content/uploads/2026/03/Peachs-Menu-03.26.pdf",
                               notes="Wed–Sun, 8am–2pm.", price=2),
    "Au Cheval": dict(website="https://www.auchevaldiner.com/chicago/home",
                      menu_url="https://www.auchevaldiner.com/chicago/menus", tags="burgers,diner,bar"),
    "Girl & the Goat": dict(website="https://www.girlandthegoat.com/chicago",
                            menu_url="https://www.girlandthegoat.com/chicago/menu", tags="new american,small plates,date night"),
    "Time Out Market": dict(closed="Closed Jan 23, 2026"),
    "Revival Food Hall": dict(rename="Sterling Food Hall", website="https://www.sterlingfoodhall.com/",
                              tags="food hall,lunch,variety", notes="Mon–Fri only (was Revival Food Hall)."),
    "Portillo's": dict(website="https://locations.portillos.com/chicago", menu_url="https://www.portillos.com/menu/restaurant/",
                       tags="hot dogs,italian beef,chicago,fast casual"),
    "Lou Malnati's": dict(website="https://www.loumalnatis.com/chicago-south-loop/",
                          menu_url="https://order.loumalnatis.com/menu/south-loop", tags="deep dish,pizza,chicago"),
    "MingHin Cuisine": dict(website="https://www.minghincuisine.com/", menu_url="https://www.minghincuisine.com/dinner-menu",
                            tags="cantonese,dim sum,seafood"),
    "Qing Xiang Yuan Dumplings": dict(website="https://qxydumpling.com/", address="2002 S Wentworth Ave #103",
                                      menu_url="https://qxydumpling.com/menu.html?location=chinatown",
                                      tags="dumplings,chinese,cheap,walk-in"),
    "Big Star": dict(website="https://www.bigstarchicago.com/location/wicker-park/",
                     menu_url="https://www.bigstarchicago.com/menu/wicker-park-food/", tags="tacos,mexican,bar,patio"),
    "Kasama": dict(website="https://www.kasamachicago.com/", menu_url="https://www.kasamachicago.com/menus",
                   tags="filipino,bakery,brunch", notes="Daytime counter service; dinner is a $325 tasting menu."),
    "First Ascent Block 37": dict(website="https://faclimbing.com/chicago/block-37/", address="108 N State St, 4th Fl"),
    "First Ascent Avondale": dict(website="https://faclimbing.com/chicago/avondale/"),
    "Movement Lincoln Park": dict(website="https://movementgyms.com/lincoln-park/"),
    "Brooklyn Boulders Chicago": dict(rename="First Ascent West Loop", website="https://faclimbing.com/westloop/",
                                      notes="Was Brooklyn Boulders (closed Jan 2026)."),
    "Ratner Athletics Center climbing wall": dict(closed="Ratner doesn't list a climbing wall"),
    "Doc Films": dict(website="https://docfilms.org/", address="1212 E 59th St (Ida Noyes Hall)"),
    "Jazz Showcase": dict(website="https://www.jazzshowcase.com/"),
    "Robust Coffee Lounge": dict(website="https://robustchicago.com/"),
    "Plein Air Cafe": dict(website="https://www.pleinaircafe.co/"),
    "Smart Museum of Art": dict(website="https://smartmuseum.uchicago.edu/", notes="Free. Tue–Sun 10–4:30."),
    "Museum of Science and Industry": dict(website="https://www.msichicago.org/"),
    "Art Institute of Chicago": dict(website="https://www.artic.edu/"),
}

# Verified-open Hyde Park / Kenwood / Woodlawn additions (Dec 2026).
NEW_PLACES = [
    # name, area, cuisine, price, address, tags, website, menu_url
    ("Roux", "hyde_park", "cajun", 2, "1055 E 55th St", "new orleans,breakfast,counter service",
     "https://rouxdiner.com/", "https://rouxdiner.com/menu"),
    ("Litehouse Whole Food Grill", "hyde_park", "healthy", 2, "1368 E 53rd St", "bowls,wraps,high protein,healthy",
     "https://litehousewholefoodgrill.com/",
     "https://order.online/store/litehouse-whole-food-grill-chicago-8041/?hideModal=true&pickup=true"),
    ("The Nile", "hyde_park", "mediterranean", 1, "1162 E 55th St", "mediterranean,shawarma,falafel,byob,high protein",
     "https://www.nilehydepark.com/", "https://www.nilehydepark.com/menu-1"),
    ("Mahari", "hyde_park", "caribbean", 3, "1504 E 55th St", "african diaspora,caribbean,creole,date night",
     "https://maharirestaurant.com/", "https://maharirestaurant.com/dinner-1"),
    ("14 Parish", "hyde_park", "caribbean", 2, "1644 E 53rd St", "caribbean,jerk,brunch,bar",
     "https://www.14parish.com/", "https://www.14parish.com/menu"),
    ("Daisy's Po-Boy and Tavern", "hyde_park", "cajun", 2, "5215 S Harper Ave", "cajun,po boys,counter service",
     "https://www.daisyspoboychicago.com/", "https://www.daisyspoboychicago.com/menu/food/"),
    ("Daley's Restaurant", "hyde_park", "diner", 1, "6257 S Cottage Grove Ave", "diner,soul food,breakfast",
     "https://www.daleysrestaurant.com/", None),
]

SEED_RECIPE_TAGS = {r[0]: r[5] for r in RECIPES}


def _fix_places(conn) -> None:
    for name, f in PLACE_FIXES.items():
        p = db.row(conn, "SELECT * FROM places WHERE name=? AND website IS NULL AND COALESCE(notes,'') NOT LIKE 'Closed%'",
                   (name,))
        if not p:
            continue
        if f.get("closed"):
            used = db.row(conn, "SELECT 1 FROM history WHERE kind='restaurant' AND ref_id=?", (p["id"],))
            conn.execute("UPDATE places SET active=?, notes=? WHERE id=?", (1 if used else 0, f["closed"], p["id"]))
            continue
        conn.execute("""UPDATE places SET name=?, website=?, menu_url=COALESCE(menu_url,?), address=COALESCE(?,address),
                        tags=COALESCE(?,tags), price=COALESCE(?,price), notes=COALESCE(notes,?) WHERE id=?""",
                     (f.get("rename", name), f.get("website"), f.get("menu_url"), f.get("address"), f.get("tags"),
                      f.get("price"), f.get("notes"), p["id"]))
    if not db.get_setting(conn, "places_v2"):
        for n, area, cui, price, addr, tags, web, menu in NEW_PLACES:
            if not db.row(conn, "SELECT 1 FROM places WHERE name=?", (n,)):
                conn.execute("""INSERT INTO places(name, type, area, cuisine, price, address, tags, website, menu_url)
                                VALUES (?, 'restaurant', ?,?,?,?,?,?,?)""", (n, area, cui, price, addr, tags, web, menu))
        db.set_setting(conn, "places_v2", True)


def enrich(conn) -> None:
    """Fill blanks added by migrations (recipe details, food categories, activity folders, verified places).
    Never overwrites anything you've edited."""
    from .activities import auto_folder
    from .fitness import repair_done_blocks, seed_library
    seed_library(conn)
    repair_done_blocks(conn)
    if not db.get_setting(conn, "been_backfilled"):  # once: places you ranked or visited before "been" existed
        conn.execute("""UPDATE places SET been=1 WHERE (tier IS NOT NULL AND COALESCE(sample_rank,0)=0)
                        OR id IN (SELECT ref_id FROM history WHERE kind='restaurant' AND COALESCE(sample,0)=0)""")
        db.set_setting(conn, "been_backfilled", True)
    for name, d in RECIPE_DETAILS.items():
        conn.execute("""UPDATE recipes SET main=COALESCE(main,?), servings=COALESCE(servings,?),
                        ingredients=COALESCE(ingredients,?), steps=COALESCE(steps,?),
                        tags=CASE WHEN tags IS NULL OR tags='' OR tags=? THEN ? ELSE tags END WHERE name=?""",
                     (d["main"], d["servings"], d["ingredients"], d["steps"], SEED_RECIPE_TAGS.get(name, ""), d["tags"], name))
    _fix_places(conn)
    for r in db.rows(conn, "SELECT id, name FROM foods WHERE category IS NULL"):
        conn.execute("UPDATE foods SET category=? WHERE id=?", (food_category(r["name"]), r["id"]))
    for r in db.rows(conn, "SELECT id, name, place_tag FROM interests WHERE folder IS NULL AND category='activity'"):
        conn.execute("UPDATE interests SET folder=? WHERE id=?", (auto_folder(r["name"], r["place_tag"]), r["id"]))
    conn.commit()
