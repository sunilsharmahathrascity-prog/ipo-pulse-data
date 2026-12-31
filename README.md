# IPO Pulse — Auto-Updating Mainline IPO & Public GMP Feed

Automated hourly dataset powering **IPO Pulse** Android APKs (`IPO_Pulse_Mainline.apk` and `IPO_Pulse_Lite.apk`).

## Live Feed URL
```
https://raw.githubusercontent.com/sunilsharmahathrascity-prog/ipo-pulse-data/main/data/ipos.json
```

## Schedule
Runs via **GitHub Actions** (`.github/workflows/update-ipos.yml`):
- Every hour from **8:00 AM IST to 8:00 PM IST**
- Once overnight at **11:00 PM IST**
- Manual trigger anytime via **Actions → Auto-Update Mainline IPO & GMP Data → Run workflow**

## Public Sources
- `gmptoday.in` public JSON API (median-of-trackers GMP)
- `Spectrumz00/india-ipo-gmp-data` open hourly GitHub dataset
- `ipo4u.in/ipo-grey-market` (Mainboard rows only)
- `theipolist.in/ipo-gmp` (Mainboard rows only)

> **Disclaimer**: Grey Market Premium (GMP) is unofficial and unregulated. Always verify official dates, price bands, valuations, and allotment results against the RHP and registrar portals.
