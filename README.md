# WARPSimLab

**Free, open-source educational personal finance and retirement simulation software**

WARPSimLab is a desktop application for examining how income, expenses, taxes, investments, and retirement assumptions affect long-term financial outcomes. It runs locally on your computer and is intended for exploration and education, not prediction or professional advice.

**Official website and downloads:** https://warpsimlab.org/downloads.html

**Source code:** https://github.com/hialanne/WARPSimLab

**License:** MIT

## What WARPSimLab does

WARPSimLab provides several complementary ways to examine a financial scenario:

- **Deterministic projections:** Project a single financial path using selected assumptions.
- **Historical Windows:** Apply a scenario to rolling periods of historical market observations.
- **Monte Carlo simulation:** Explore outcomes across simulated market paths.
- **Scenario Explorer:** Compare a baseline scenario with changes to financial assumptions.
- **Reports and visualizations:** Examine cash flow, portfolio values, taxes, asset allocation, and other simulation results.

The model supports a range of household financial inputs, including investment accounts, Social Security, pensions, annuities, retirement withdrawals, and changing expenses. Tax rules and market behavior are modeled with simplifying assumptions and should not be treated as authoritative projections.

## Download and install

Download WARPSimLab from the **official website**:

https://warpsimlab.org/downloads.html

The website links to release files hosted on GitHub. GitHub hosts the downloadable artifacts and source repository; warpsimlab.org is the primary user-facing download site.

### Windows (packaged application)

The Windows distribution is a ZIP archive containing the application.

1. Download the Windows ZIP from the official website.
2. Extract the **entire** ZIP archive to a folder.
3. Keep the extracted application files and directories together.
4. Run `WARPSimLab.exe` from the extracted folder.

WARPSimLab 4.6.1's Windows executable is digitally signed. Windows SmartScreen can nevertheless warn about newly published or unfamiliar software; code signing does not guarantee immediate SmartScreen reputation.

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

Removing the quarantine attribute bypasses a Gatekeeper check; it does not sign or validate the application. Do not use either method to bypass an explicit macOS malware-detection alert.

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

### macOS (run from source)

If you prefer source execution, install Python 3.13 and open Terminal in the repository or extracted source directory:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m pip install pyobjc-framework-Cocoa
python3 WARPSimLab.py
```

The packaged DMG is the simpler option for users who do not need a Python development environment.

## Privacy and data

WARPSimLab is designed to process entered financial information locally. It does not intentionally transmit personal financial scenario data to external services. Review the official website for current documentation and disclosures.

## Reports and analysis

WARPSimLab can produce graphical and tabular outputs, including an executive summary, year-by-year results, tax analysis, and risk reports for Historical Windows and Monte Carlo simulations. Its calculations depend on the assumptions, historical data, rules, and methods selected in the application.

Historical outcomes do not predict future investment returns. Monte Carlo scenarios are simulated possibilities, not probabilities of particular personal outcomes guaranteed by the software.

## Development and testing

WARPSimLab is a Python application using Tkinter and Matplotlib. The root-level `WARPSimLab.py` file launches the application.

After installing dependencies from `requirements.txt`, run the automated tests with:

```bash
python -m pytest
```

The repository contains platform-specific PyInstaller specifications and GitHub Actions workflows used to package release builds. Build and release instructions are in `BUILDING.md`.

Bug reports, contributions, and source browsing are available at:

https://github.com/hialanne/WARPSimLab

## Limitations and disclaimer

WARPSimLab is an educational simulator, not a financial planning, accounting, or tax-preparation service. Its financial and tax models are simplified and may not reflect all current laws, circumstances, or market behavior. Results are not guaranteed and should not be used as the sole basis for financial decisions.

WARPSimLab does not provide financial, tax, legal, or investment advice.

## License

WARPSimLab is free and open source under the MIT License. See `LICENSE.txt` for the complete license.
