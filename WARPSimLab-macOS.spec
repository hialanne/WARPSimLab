
# -*- mode: python ; coding: utf-8 -*-
# WARPSimLab-macOS.spec


a = Analysis(
    ['WARPSimLab.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('src/warpsimlab/dataFiles/financialMarketHistory.json', 'dataFiles'),
        ('src/warpsimlab/dataFiles/us_asset_returns.json', 'dataFiles'),
        ('src/warpsimlab/dataFiles/us_inflation.json', 'dataFiles'),
        ('src/warpsimlab/dataFiles/us_federal_tax.json', 'dataFiles'),
        ('src/warpsimlab/dataFiles/us_state_tax.json', 'dataFiles'),
        ('src/warpsimlab/dataFiles/us_medicare.json', 'dataFiles'),
        ('src/warpsimlab/docs/getting_started.pdf', 'docs'),
        ('src/warpsimlab/docs/getting_started_advanced.pdf', 'docs'),
        ('src/warpsimlab/docs/faq.pdf', 'docs'),
        ('src/warpsimlab/exampleFiles/financialDataAverageSingle.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataAverageMarried.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataFiftiesSingle.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataFiftiesMarried.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataRetired.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataRetiredBad.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataThirtiesSingle.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataThirtiesMarried.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataSeventiesSingle.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataSeventiesMarried.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataUpperSingle.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataUpperMarried.json', 'exampleFiles'),
        ('src/warpsimlab/exampleFiles/financialDataZero.json', 'exampleFiles'),
        ('LICENSE.txt', '.'),
        ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={
        'matplotlib': {
            'backends': 'TkAgg',
        },
    },
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='WARPSimLab',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    target_arch='arm64',
    contents_directory="Internal",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='WARPSimLab',
)

app = BUNDLE(
    coll,
    name='WARPSimLab.app',
    icon=None,
    bundle_identifier='org.warpsimlab.app',
    info_plist={
        'NSHighResolutionCapable': True,
    },
)

