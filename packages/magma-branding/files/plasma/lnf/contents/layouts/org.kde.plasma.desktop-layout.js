// Magma Linux default Plasma layout: one floating bottom panel.
var panel = new Panel
panel.height = 2 * Math.ceil(gridUnit * 2.5 / 2)
panel.floating = true

var kickoff = panel.addWidget("org.kde.plasma.kickoff")
kickoff.currentConfigGroup = ["General"]
kickoff.writeConfig("icon", "magma-logo")

panel.addWidget("org.kde.plasma.pager")

var tasks = panel.addWidget("org.kde.plasma.icontasks")
tasks.currentConfigGroup = ["General"]
tasks.writeConfig("launchers", [
    "applications:librewolf.desktop",
    "applications:org.kde.dolphin.desktop",
    "applications:org.magmalinux.Terminal.desktop",
    "applications:org.magmalinux.Store.desktop",
    "applications:Vesper.desktop",
    "applications:magma-welcome.desktop"
])

panel.addWidget("org.kde.plasma.marginsseparator")
panel.addWidget("org.kde.plasma.systemtray")
panel.addWidget("org.kde.plasma.digitalclock")
panel.addWidget("org.kde.plasma.showdesktop")

var desktopsArray = desktopsForActivity(currentActivity())
for (var j = 0; j < desktopsArray.length; j++) {
    desktopsArray[j].wallpaperPlugin = "org.kde.image"
    desktopsArray[j].currentConfigGroup = ["Wallpaper", "org.kde.image", "General"]
    desktopsArray[j].writeConfig("Image", "file:///usr/share/wallpapers/Magma/")
}
