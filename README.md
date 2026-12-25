![Screenshot](Arts/SpaCats%20LogoSmall.png)

Spacats Utils is a lightweight collection of essential utilities and helper tools used across various Spacats projects.

Main features:
- Controller hub + controller logic
- Simple MonoTween system with pause, chaining, repeat, and step logic

MonoTween Controller tests:
1) Device: Android TechnoSpark 8C (Android 11)
- Spawning 1k tweens instantly takes about 1.4–7ms
- Running 1k tweens at the same time costs 0.4ms
- At around 40k tweens there is no any single frame loss
2) On PC… testing feels pointless — you can push around 50k tweens at the same time with no loss, but honestly, you’ll probably never need that many unless you’re summoning the Tweenpocalypse.

INSTALLATION
1) Open Unity and go to the top menu:
2) Window → Package Manager.
3) In the Package Manager window, click the "+" button in the top-left corner.
4) Select "Add package from git URL..." from the dropdown.
5) Paste the GitHub repository link:
https://github.com/IWeeskey/SpacatsUtils.git
6) Click "Add" and wait for Unity to download and install the package.
7) Once installed, you can find the scripts and assets inside your Packages folder in Unity. Also you can check out the examples.

DOCS:
EN:
- [Singleton, Controller, ControllersHub](Docs/EN/1%20Singleton,%20Controller,%20ControllersHub.md)
- [MonoTween](Docs/EN/2%20MonoTween.md)
- [Other utilities](Docs/EN/3%20Other%20utilities.md)

RU:
- [Обзор пакета и аудит](Docs/RU/0%20Обзор%20пакета%20и%20аудит.md)
- [Singleton, Controller, ControllersHub](Docs/RU/1%20Singleton,%20Controller,%20ControllersHub.md)
- [MonoTween](Docs/RU/2%20MonoTween.md)
- [Other utilities](Docs/RU/3%20Other%20utilities.md)
- [Ассеты, шрифты, конфиги и примеры](Docs/RU/4%20Ассеты,%20шрифты,%20конфиги%20и%20примеры.md)

Agent guide: [CLAUDE.md](CLAUDE.md)

Note: `Examples~` contains the package samples (tracked in git; `package.json` → `samples[0].path` points to `Examples~/Spacats Utils Examples`), while `Examples/` is the local working folder for scenes/tests and must not be committed with scenes.

Should work on any unity versions above 2019
Tested on Unity Versions:
2022.3.39f1
2023.2.20f1
