# Pine & Pour: ordering website

Your original design, now a working shop: customers browse the menu, add dishes
to a cart, register or log in, and pay by UPI, card, net banking, wallet or cash on
delivery. Staff manage the menu, prices and orders from an admin area.

## Run it on your computer
    pip install -r requirements.txt
    python app.py
Open http://127.0.0.1:5000

The first run creates `pineandpour.db` and loads all 771 menu items from your page,
each with its own price.

## Settings (environment variables)
| Name | What it does |
|---|---|
| ADMIN_PASSWORD | Staff password for /admin. Default is admin123. Change it. |
| SECRET_KEY | Long random text that protects login sessions. |
| UPI_ID | Your restaurant UPI ID (for example name@okhdfcbank). Turns on the real UPI payment link. |
| SHOP_ADDRESS, SHOP_PHONE | Shown in the footer. |
| DELIVERY_FEE | Delivery charge in rupees. Default 0 (free). |

Windows: `set ADMIN_PASSWORD=yourpassword`   Mac/Linux: `export ADMIN_PASSWORD=yourpassword`

## Staff area
Go to /admin (footer link "Staff sign in").
- Orders: see items, address and payment, set status, mark as paid.
- Menu and prices: edit any name, price or description, hide a dish, delete it, or add new ones.
- Reservations: table requests from the home page.

## Payments: what is real and what is demo
- Cash on delivery: fully working.
- UPI: fully working once you set UPI_ID. The customer taps a link that opens their UPI app
  with the amount filled in, then enters the reference number. You check it in your bank app
  and press "Mark as paid" in Orders. No fees, no gateway account.
- Card, net banking, wallet: demo screen only (no money moves, no card details are collected).
  To accept these, open a Razorpay, Cashfree or PayU account. In `pay()` in app.py, create a
  gateway order, open their checkout, and mark the order Paid only after verifying their
  signature on the server. Never store card numbers yourself.

## About the prices
Most categories in your page had one price per dish or per category, and those are used as is.
A few categories had price tiers (for example "Hot ₹280, Iced ₹340, Signature lattes ₹420").
For those, seed.py picks the tier from the dish name. Check Coffee, Tea, Pastries,
Ice Cream, and the Breakfast categories in Admin > Menu and correct anything that is wrong.
"Customise Your Ice Cream" became "Build your own" items at ₹360 and add-ons at ₹60.

## Putting it online
Use a host that runs Python (Render, Railway, PythonAnywhere or a VPS) and start it with
    gunicorn app:app
Use HTTPS, set the environment variables above, and keep the .db file on a persistent disk.
