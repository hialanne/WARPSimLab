# WARPSimLab

**Free, open-source personal finance and retirement planning software for U.S. households**

WARPSimLab lets you explore how retirement dates, spending, taxes and investment returns affect your finances year by year. Model one person or a couple, change an assumption and see how the results change.

The desktop application runs locally on Windows, macOS and Linux. Once installed, you can run simulations offline without an account or subscription. Your financial data stays on your computer.

[Download WARPSimLab](https://warpsimlab.org/downloads.html) · [Website](https://warpsimlab.org/) · [Reports](#reports) · [Installation](#download-and-install) · [Source code](https://github.com/hialanne/WARPSimLab) · [MIT License](LICENSE.txt)

## Explore a retirement plan

What happens if you retire two years earlier? What if the stock market drops just as you start drawing from your savings? How much could you leave to your heirs?

**Scenario Explorer** lets you compare two scenarios side by side. Move sliders for retirement age, Social Security claiming age, spending, inflation, investment fees or asset allocation and watch the charts change.

WARPSimLab offers three ways to examine the same plan.

| Simulation | How it works |
| --- | --- |
| **Deterministic projection** | Follow a single path using geometric average returns to model compound growth. |
| **Historical Windows** | Replay actual annual market returns and inflation over rolling periods of U.S. history. With data from 1872 through 2025, a 30-year plan can be tested against 125 overlapping periods. |
| **Monte Carlo simulation** | Generate many possible market paths using return, volatility and correlation assumptions for stocks, bonds and cash. Examine the range of outcomes and how often investments run out. |

![Monte Carlo simulation over 30 years. The median inflation-adjusted portfolio value rises from about $80,000 to $600,000, with a dip around year 16.] <img src="warpsimlab-org/images/MonteCarlo4.png" width="60%" alt="Monte Carlo simulation">

*The dark blue line shows the median portfolio value each year in inflation-adjusted dollars. The shaded bands contain the middle 20%, 40%, 60%, 80% and 98% of simulated values for that year.*

## Financial modeling in version 4.7.0

| Area | What you can model |
| --- | --- |
| Household | Separate retirement ages and lifespans for each person, with changes to income, expenses, account ownership and tax filing status after the first death. |
| Income and expenses | Wages, Social Security benefits, pensions, annuities, additional income, recurring expenses and one-time purchases. |
| Savings and investments | Taxable, tax-deferred, Roth and health savings accounts (HSAs) by owner. Set a stock, bond and cash mix for each account and explore annual rebalancing and investment fees. |
| Real estate | Track home equity and appreciation in the deterministic projection and see how property contributes to the estate. Monte Carlo and Historical Windows exclude real estate. |
| Retirement withdrawals | Fund expenses from savings or compare percentage-based, fixed-dollar and required-distribution strategies. |
| Roth conversions | Schedule conversions by person and age, then examine their effect on taxes and account balances. |
| Retirement distributions | Required minimum distributions (RMDs) by birth cohort and qualified charitable distributions (QCDs). |
| Federal and state taxes | Estimate federal income and payroll taxes, taxable Social Security benefits, qualified dividends and state income taxes for all 50 states and Washington, D.C. State estimates vary in detail. The model omits realized capital gains on taxable investment sales. |
| Medicare | Estimate premiums and income-related monthly adjustment amounts (IRMAA) for Parts B and D using income from two years earlier. |
| Market assumptions | Choose among nine historical periods or adjust returns and inflation. Test sequence-of-returns risk by choosing the timing, severity and duration of a market downturn. |
| Longevity and estate | Explore how lifespan, market conditions and the timing of a downturn affect what remains for beneficiaries. |

## Reports

WARPSimLab produces nine reports. Open them in a browser to view, print or save as PDF. Selected reports also offer CSV output for spreadsheet analysis.

| Report | What it shows |
| --- | --- |
| **Executive Summary** | Key financial results, charts and assumptions in a shareable overview. |
| **Year-by-Year Details** | Annual income, expenses, withdrawals, taxes, account balances and life events. |
| **Tax and Medicare** | Annual and lifetime taxes, tax brackets, taxable Social Security, Medicare surcharges, RMDs and Roth activity. |
| **Monte Carlo Risk** | The range of simulated portfolio values and how often and when investments run out. |
| **Historical Window Risk** | Outcomes across historical periods, including the five best and five worst starting years. |
| **Spending Comparison** | How up to seven spending levels affect portfolio depletion, ending balances and lifetime taxes. |
| **Asset Allocation Comparison** | How the current investment mix compares with up to six alternative stock allocations. |
| **Retirement & Social Security Comparison** | How combinations of retirement and claiming ages affect income, portfolio depletion and ending balances. |
| **Estate Report** | Projected assets by account type under different lifespans and market conditions, before estate, inheritance and beneficiaries’ income taxes. |

**Reading the depletion rate.** A path counts as depleted if the investment portfolio reaches zero in any year, even if it recovers later. Real estate is excluded. For example, if 25 of 500 paths reach zero, the depletion rate is 5%.

## Download and install

Visit the [downloads page](https://warpsimlab.org/downloads.html) for available packages and release versions.

### Windows (packaged application)

The Windows distribution is a ZIP archive containing the application.

1. Download the Windows ZIP from the official website.
2. Extract the **entire** ZIP archive to a folder.
3. Keep the extracted application files and directories together.
4. Run `WARPSimLab.exe` from the extracted folder.

The Windows executable for version 4.6.1 is digitally signed. Windows SmartScreen can nevertheless warn about newly published or unfamiliar software. Code signing does not guarantee immediate SmartScreen reputation.

### macOS (Apple Silicon packaged application, 4.6.1)

The macOS distribution is a `.dmg` disk image for Apple Silicon (ARM64).

1. Download the macOS DMG from the official website.
2. Open the DMG and drag `WARPSimLab.app` to **Applications**.
3. Open WARPSimLab from Applications.

**Important:** The macOS 4.6.1 build is not signed or notarized by Apple. macOS Gatekeeper may block its first launch. The DMG includes `README-First.txt`, which explains the warning and provides two ways to proceed if you trust the download.

**Option A - System Settings:** Attempt to launch WARPSimLab, dismiss the warning, then open **System Settings > Privacy & Security > Open Anyway**. Confirm and open the application.

**Option B - Terminal:** After copying the app to Applications, run:

```bash
xattr -dr com.apple.quarantine /Applications/WARPSimLab.app
```

Removing the quarantine attribute bypasses a Gatekeeper check. It does not sign or validate the application. Do not use either method to bypass an explicit macOS malware-detection alert.

Apple documents the graphical procedure at https://support.apple.com/en-us/102445.

### Ubuntu / Linux (run from source)

Ubuntu users can run WARPSimLab directly from Python source. These commands assume a current Ubuntu installation and an extracted source distribution or a clone of this repository.

Install the operating-system prerequisites:

```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip python3-tk
```

From the WARPSimLab repository or extracted source directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 WARPSimLab.py
```

To run it again, activate the same virtual environment and run `python3 WARPSimLab.py`. Depending on the Ubuntu release, additional system packages for NumPy or Matplotlib may be needed.

## Development and testing

WARPSimLab is a Python application using Tkinter and Matplotlib. The root-level `WARPSimLab.py` file launches the application.

After installing dependencies from `requirements.txt`, run the automated tests with:

```bash
python -m pytest
```

The repository contains platform-specific PyInstaller specifications and GitHub Actions workflows used to package release builds. Build and release instructions are in [BUILDING.md](BUILDING.md).

[Report a bug](https://github.com/hialanne/WARPSimLab/issues) or [browse the source code](https://github.com/hialanne/WARPSimLab). When reporting a problem, include the version, operating system and steps to reproduce it using a fictional household.

## License

WARPSimLab is free and open source under the [MIT License](LICENSE.txt).

## Disclaimer

WARPSimLab is an educational simulator. Results depend on the assumptions and simplified financial and tax models used. They do not constitute financial, tax, legal or investment advice.
