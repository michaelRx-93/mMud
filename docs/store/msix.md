# Publishing mMud to the Microsoft Store

Everything needed to take mMud from source to a Store listing, and what
to do when a new version is ready.

## 0. What you need

- A **Microsoft Store developer account** (free — see step 1).
- A **Windows** environment to build the package: either a Windows PC/VM,
  or the **`Build MSIX` GitHub Actions workflow** (recommended — no Windows
  machine required). The MSIX tools (`makeappx.exe`) only run on Windows.
- The app's version in `meta.py` (`VERSION`) — the MSIX version is stamped
  from it automatically (see step 5).

## 1. Create the developer account (free)

1. Go to **https://storedeveloper.microsoft.com** and sign in with a
   personal Microsoft account. *(Use this exact URL — entering through
   Partner Center or Visual Studio shows the older, paid flow.)*
2. Choose **Individual** and verify your identity with a government-issued
   ID and a selfie. There is **no registration fee** and no credit card.
3. Once verified you land in **Partner Center**
   (https://partner.microsoft.com/dashboard).

> An Individual account publishes under your own name. Switching an
> Individual account to a Company account later is not supported — you
> would create a new Company account instead.

## 2. Create the app and get its identity

1. In Partner Center: **App management → New product → Microsoft Store app**
   (or "Microsoft-stored apps").
2. Fill in the basics (name, category, description, pricing — pick **Free**
   to start).
3. Open the app's **"Package identity"** / **"Product identity"** page.
   Microsoft shows two values you must copy into the manifest:
   - **Package/Identity name** (e.g. `12345YourName.mMud`)
   - **Publisher** (a `CN=<long-hash>` string)

## 3. Fill in the manifest

Edit `msix/AppxManifest.xml` and replace the two placeholder values:

```xml
<Identity
  Name="MichaelRx.mMud"                      <!-- ← Package identity name -->
  Publisher="CN=REPLACE_ME"                   <!-- ← CN=<hash> from Partner Center -->
  ...
```

`tools/make_msix.py` prints a warning while `REPLACE_ME` is still present,
so you can't accidentally ship a placeholder package.

## 4. Build the MSIX

**Via GitHub Actions (recommended):** push the repo (or run the workflow
manually from the **Actions** tab → *Build MSIX*). It builds on a
`windows-latest` runner and uploads `mMud.msix` as an artifact you can
download.

**Locally on Windows:** run `build_msix.bat` (needs Python 3 and the Windows
SDK with the *Windows App Certification Kit* feature, which provides
`makeappx.exe`).

The package is **not** code-signed by these scripts — the Store re-signs
MSIX packages you submit through Partner Center, so there is no
certificate to manage and no SmartScreen prompt for Store installs.

## 5. Versioning

The MSIX version is a four-part `Major.Minor.Build.Revision` stamped from
`meta.py`'s `VERSION` at pack time (`0.2.0` → `0.2.0.0`). To ship an
update, **bump `VERSION` in `meta.py`**, rebuild, and submit — the Store
only accepts a version higher than the one currently live.

## 6. Submit and pass certification

In Partner Center, open a new **submission** for the app and work through:

1. **Pricing and availability** — free, choose markets.
2. **Properties** — category and capabilities.
3. **Age rating** — complete the questionnaire (mMud is a utility; expect a
   low/everyone rating).
4. **Packages** — upload `mMud.msix`. It should show **Validated**.
5. **Store listings** — add the description, screenshots and logos.
6. **Submission options** — this is where the two full-trust requirements
   go (below), plus any notes for the certification team.

### `runFullTrust` justification (required)

mMud declares the restricted `runFullTrust` capability, so Microsoft
requires a written justification. Paste something like:

> mMud is a desktop MUD client. It requires full trust because it must
> (1) open outbound Telnet and SSH connections to arbitrary game/MUD
> servers that the user configures, and (2) read and write its own
> configuration and profile files — which may contain the user's MUD and
> SSH credentials — in the user's profile directory. These are ordinary
> desktop-application behaviours that a sandboxed UWP app cannot perform.
> The app collects no data and has no network endpoint other than the
> servers the user connects to.

### Privacy policy (required)

Full-trust submissions must declare a privacy-policy URL. Host
`docs/store/privacy-policy.md` (e.g. via GitHub Pages or any HTTPS page)
and paste that URL into the submission. The policy states plainly that
mMud collects nothing and stores credentials locally only.

### Policy notes for certification

- mMud is a **text/MUD terminal client**, not a browser and not a game
  console/platform emulator, so the usual restricted-capability and
  "emulates a game system" policies do not apply. If certification asks,
  explain it is a Telnet/SSH client for text games.
- Every submission (including updates) goes through an automated + manual
  review; it typically takes a few days, not weeks.

## 7. Updating

Bump `meta.py` `VERSION` → rebuild (CI or `build_msix.bat`) → upload the
new `mMud.msix` as a new submission. Nothing else changes.

## Files involved

| File | Purpose |
| --- | --- |
| `msix/AppxManifest.xml` | Package manifest (edit identity in step 3) |
| `tools/make_icons.py` | Renders icons **and** the MSIX logo set |
| `tools/make_msix.py` | Stages + packs the MSIX (Windows only) |
| `.github/workflows/msix.yml` | Builds the MSIX on `windows-latest` |
| `build_msix.bat` | One-shot local Windows build |
| `docs/store/privacy-policy.md` | Hostable privacy policy |