# Restaurant Billing for Windows

Offline restaurant POS and billing desktop app built with Python, PySide6 and SQLite. The Windows installer bundles the complete app and local food photos; normal operation does not require Python or an internet connection.

## Features

- Dark restaurant dashboard with sales, order and tax summaries, seven-day revenue chart and payment totals.
- In-app Admin/Counter workspace selection, separate password-protected sign-in and restaurant-name setup on first launch.
- Preloaded sample menu, categories and food photos. Edit or replace sample prices and dishes in Admin; tax starts at 0% so the restaurant can set its applicable item rates.
- Touch-sized, photo-backed menu tiles; category filtering and item search; dine-in tables, takeaway, cart notes and quantities.
- Cash, UPI, Card and split payments; printed receipts, kitchen tickets, reprints and admin-authorized order cancellation.
- Store-room ingredient stock, opening balances, deliveries, wastage/adjustments, low-stock warnings and per-menu-item recipes. Recipe stock is consumed when an order is paid and restored if an authorized cancellation is made.
- Bill printing creates a two-section job: customer receipt followed by a kitchen preparation copy. Kitchen-only tickets are also available while building an order.
- Table status and menu management, user accounts, GSTIN/restaurant details, printer selection and sales summaries.
- A once-daily startup prompt to back up the complete local SQLite database, including orders, payment/report source data, settings and stock. Backups can also be created or restored from Admin settings.

## First launch

The installer creates application shortcuts. On first run, enter the restaurant name and create an Admin and Counter account; passwords must be at least eight characters. The restaurant name is shown in the navigation and printed bills. There are no shared/default passwords.

The sample menu uses indicative INR prices and generic demo dishes. Review and update prices, menu, taxes, restaurant details and printer settings before taking live orders. Sample images are packaged locally and never downloaded by the app.

## Build the standalone setup installer

Build on a Windows 10/11 machine (64-bit). Inno Setup 6 and Python are build-time tools and are not dependencies on a customer's computer.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
winget install --id JRSoftware.InnoSetup --exact --scope user
.\build_windows.ps1
```

The build produces a standalone one-file build and setup installer:

- `dist\RestaurantBilling.exe`: one-file standalone executable containing Python, PySide6 and the menu photos.
- `dist\RestaurantBilling-Setup.exe`: Windows installer that installs the standalone app, adds Start Menu shortcuts and optionally creates a desktop shortcut.

The installed app stores its SQLite database and backups in `%APPDATA%\RestaurantBilling`. The startup backup prompt appears after a successful sign-in on the first launch of each day; choosing “No” dismisses it for that day. Uninstalling the app does not intentionally delete this user data. Set `RESTAURANT_BILLING_DATA` to a different local folder before launch if you need to move the database.

## Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

## Offline food-image assets

Food preview photos are bundled under `assets\food` and licensed for use from Unsplash. Source photo pages:

- https://images.unsplash.com/photo-1568901346375-23c9450c58cd
- https://images.unsplash.com/photo-1579751626657-72bc17010498
- https://images.unsplash.com/photo-1473093295043-cdd812d0e601
- https://images.unsplash.com/photo-1512621776951-a57141f2eefd
- https://images.unsplash.com/photo-1532550907401-a500c9a57435
- https://images.unsplash.com/photo-1578985545062-69928b1d9587
- https://images.unsplash.com/photo-1509042239860-f550ce710b93
- https://images.unsplash.com/photo-1573080496219-bb080dd4f877

This software provides GST-ready fields and tax summaries, not certified GST e-invoicing or tax advice. Configure tax rates and invoice details for the restaurant's local requirements.
