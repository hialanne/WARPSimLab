WARPSimLab 4.6.1 - macOS Installation
====================================

WARPSimLab is free, open-source educational personal finance and
retirement simulation software.

Official download site: https://warpsimlab.org/downloads.html

WHY macOS MAY BLOCK WARPSIMLAB
-----------------------------

This version of WARPSimLab for macOS is not digitally signed or
notarized by Apple. macOS Gatekeeper may therefore prevent the app
from opening and display a warning that the developer cannot be
verified or that Apple cannot check the app for malicious software.

This warning does not, by itself, mean malware was found. It means
Apple has not verified this particular distribution. The procedures
below make an exception to a macOS security check; they do not sign,
notarize, or independently verify the application. Only proceed if
you trust the copy you downloaded.

INSTALLATION
------------

1. Download the macOS disk image (.dmg) using the official website.
2. Open the .dmg file.
3. Drag WARPSimLab.app to the Applications folder.
4. Try opening WARPSimLab from Applications.
5. If macOS blocks the app because it is unsigned or unnotarized,
   choose ONE of the methods below.

METHOD 1 - SYSTEM SETTINGS (RECOMMENDED; NO TERMINAL)
----------------------------------------------------

1. After attempting to open WARPSimLab, dismiss the security alert
   using Done or Cancel, as offered.
2. Open Apple menu > System Settings > Privacy & Security.
3. Scroll down and find the message about WARPSimLab being blocked.
4. Click Open Anyway.
5. Confirm your choice, authenticate if prompted, and click Open.

macOS normally saves this exception, so subsequent launches should
work by opening WARPSimLab normally. The Open Anyway control appears
after macOS has blocked an attempt to open the app.

METHOD 2 - TERMINAL (REMOVE THE QUARANTINE ATTRIBUTE)
-----------------------------------------------------

After dragging WARPSimLab.app into Applications, open Terminal and run:

    xattr -dr com.apple.quarantine /Applications/WARPSimLab.app

Then open WARPSimLab from Applications.

If Terminal reports a permission error and you have administrator
access, you can instead run:

    sudo xattr -dr com.apple.quarantine /Applications/WARPSimLab.app

This command removes the quarantine attribute from the installed app,
bypassing that Gatekeeper check. It does not validate the app's safety.

IMPORTANT
---------

These procedures address warnings about an unidentified developer or
an app that has not been notarized. If macOS explicitly reports that
it detected malware or that the app will damage your computer, do not
use these procedures to bypass that alert.

Official website and downloads:
    https://warpsimlab.org/downloads.html

Apple's explanation of Gatekeeper and Open Anyway:
    https://support.apple.com/en-us/102445

WARPSimLab is provided for educational exploration, not as financial,
tax, legal, or investment advice. The source code is published under
the MIT License.
