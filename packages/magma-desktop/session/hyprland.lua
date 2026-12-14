-- ============================================================
--  Magma Desktop — the Magma Linux desktop session
--  Shell (bar, dock, launcher, power menu): magma-shell
--  Window management: Hyprland (Lua config, 0.57+)
--  This file is yours: Magma never overwrites it.
--  Keybinding cheatsheet: SUPER + F1
--  Docs: https://wiki.hypr.land/configuring/
-- ============================================================

local terminal    = "magma-terminal"
local fileManager = "dolphin"
local browser     = "librewolf"
local menu        = "magma-shell launcher"
-- wallpaper: change it with  magma-wallpaper <file>  (or edit ~/.config/magma-desktop/wallpaper)
local wpfile = io.open(os.getenv("HOME") .. "/.config/magma-desktop/wallpaper")
local wallpaper = wpfile and wpfile:read("*l") or "/usr/share/backgrounds/magma/wallpaper-MagmaEmbers.png"
if wpfile then wpfile:close() end
local mainMod     = "SUPER"

-- bind helper: a dispatcher that fails to build never breaks the config
local function bind(keys, build, opts)
    local ok, dsp = pcall(build)
    if ok and dsp then
        hl.bind(keys, dsp, opts)
    end
end
local function run(cmd) return function() return hl.dsp.exec_cmd(cmd) end end

---------------- MONITORS ----------------
-- scale = 1 by default; for a HiDPI screen use scale = "auto" or 1.5 / 2
hl.monitor({ output = "", mode = "preferred", position = "auto", scale = 1 })

---------------- AUTOSTART ----------------
hl.on("hyprland.start", function()
    hl.exec_cmd("magma-shell")
    hl.exec_cmd("mako")
    hl.exec_cmd("swaybg -m fill -i " .. wallpaper)
    hl.exec_cmd("hypridle")
    hl.exec_cmd("nm-applet --indicator")
    hl.exec_cmd("systemctl --user start hyprpolkitagent")
    hl.exec_cmd("wl-paste --watch cliphist store")
    hl.exec_cmd("magma-welcome --autostart")
end)

---------------- ENVIRONMENT ----------------
hl.env("XCURSOR_SIZE", "24")
hl.env("HYPRCURSOR_SIZE", "24")
hl.env("XCURSOR_THEME", "breeze_cursors")
hl.env("QT_QPA_PLATFORM", "wayland;xcb")
hl.env("GDK_BACKEND", "wayland,x11,*")
hl.env("XDG_CURRENT_DESKTOP", "Magma:Hyprland")
hl.env("XDG_SESSION_DESKTOP", "Hyprland")

---------------- LOOK AND FEEL (Magma) ----------------
hl.config({
    general = {
        gaps_in  = 5,
        gaps_out = 12,
        border_size = 2,
        col = {
            active_border   = { colors = { "rgba(ff6a00ee)", "rgba(ffb020ee)" }, angle = 45 },
            inactive_border = "rgba(3a2a24aa)",
        },
        resize_on_border = true,
        allow_tearing = false,
        layout = "dwindle",
    },
    decoration = {
        rounding = 10,
        rounding_power = 2,
        active_opacity = 1.0,
        inactive_opacity = 0.95,
        shadow = { enabled = true, range = 12, render_power = 3, color = 0xaa1a0805 },
        blur = { enabled = true, size = 6, passes = 2, vibrancy = 0.17 },
    },
    animations = { enabled = true },
    dwindle = { preserve_split = true },
    master = { new_status = "master" },
    misc = {
        force_default_wallpaper = 0,
        disable_hyprland_logo   = true,
        disable_splash_rendering = true,
    },
    input = {
        kb_layout = "us",
        follow_mouse = 1,
        sensitivity = 0,
        touchpad = { natural_scroll = true },
    },
})

hl.curve("easeOutQuint", { type = "bezier", points = { {0.23, 1}, {0.32, 1} } })
hl.curve("linear",       { type = "bezier", points = { {0, 0}, {1, 1} } })
hl.curve("almostLinear", { type = "bezier", points = { {0.5, 0.5}, {0.75, 1} } })
hl.curve("quick",        { type = "bezier", points = { {0.15, 0}, {0.1, 1} } })
hl.animation({ leaf = "global",     enabled = true, speed = 10,   bezier = "default" })
hl.animation({ leaf = "border",     enabled = true, speed = 5.39, bezier = "easeOutQuint" })
hl.animation({ leaf = "windowsIn",  enabled = true, speed = 4.1,  bezier = "easeOutQuint", style = "popin 87%" })
hl.animation({ leaf = "windowsOut", enabled = true, speed = 1.49, bezier = "linear",       style = "popin 87%" })
hl.animation({ leaf = "fade",       enabled = true, speed = 3.03, bezier = "quick" })
hl.animation({ leaf = "layers",     enabled = true, speed = 3.81, bezier = "easeOutQuint" })
hl.animation({ leaf = "workspaces", enabled = true, speed = 1.94, bezier = "almostLinear", style = "fade" })

hl.gesture({ fingers = 3, direction = "horizontal", action = "workspace" })

---------------- KEYBINDINGS ----------------
bind(mainMod .. " + Return",      run(terminal))
bind(mainMod .. " + Q",           function() return hl.dsp.window.close() end)
bind(mainMod .. " + D",           run(menu))
bind(mainMod .. " + Space",       run(menu))
bind(mainMod .. " + E",           run(fileManager))
bind(mainMod .. " + B",           run(browser))
bind(mainMod .. " + L",           run("hyprlock"))
bind(mainMod .. " + C",           run("cliphist list | rofi -dmenu -p clipboard | cliphist decode | wl-copy"))
bind(mainMod .. " + F1",          run("magma-hypr-keys"))
bind(mainMod .. " + SHIFT + E",   run("magma-shell power"))
bind(mainMod .. " + grave",       run("magma-terminal --quake"))
bind(mainMod .. " + A",           run("magma-store"))
bind(mainMod .. " + O",           run("magma-terminal -e 'bash -c \"magma-opsec status; read -p Close\"'"))
bind(mainMod .. " + V",           function() return hl.dsp.window.float({ action = "toggle" }) end)
bind(mainMod .. " + F",           function() return hl.dsp.window.fullscreen() end)
bind(mainMod .. " + P",           function() return hl.dsp.window.pseudo() end)
bind(mainMod .. " + J",           function() return hl.dsp.layout("togglesplit") end)
bind("Print",                     run([[grim -g "$(slurp)" - | wl-copy && notify-send "Screenshot" "Area copied to clipboard"]]))
bind("SHIFT + Print",             run([[mkdir -p ~/Pictures && grim ~/Pictures/screenshot-$(date +%F-%H%M%S).png && notify-send "Screenshot" "Saved to ~/Pictures"]]))

for _, d in ipairs({ "left", "right", "up", "down" }) do
    bind(mainMod .. " + " .. d,           function() return hl.dsp.focus({ direction = d }) end)
    bind(mainMod .. " + SHIFT + " .. d,   function() return hl.dsp.window.swap({ direction = d }) end)
end

for i = 1, 10 do
    local key = i % 10
    bind(mainMod .. " + " .. key,         function() return hl.dsp.focus({ workspace = i }) end)
    bind(mainMod .. " + SHIFT + " .. key, function() return hl.dsp.window.move({ workspace = i }) end)
end

bind(mainMod .. " + S",         function() return hl.dsp.workspace.toggle_special("scratch") end)
bind(mainMod .. " + SHIFT + S", function() return hl.dsp.window.move({ workspace = "special:scratch" }) end)
bind(mainMod .. " + mouse_down", function() return hl.dsp.focus({ workspace = "e+1" }) end)
bind(mainMod .. " + mouse_up",   function() return hl.dsp.focus({ workspace = "e-1" }) end)
bind(mainMod .. " + mouse:272",  function() return hl.dsp.window.drag() end,   { mouse = true })
bind(mainMod .. " + mouse:273",  function() return hl.dsp.window.resize() end, { mouse = true })

bind("XF86AudioRaiseVolume",  run("wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+"), { locked = true, repeating = true })
bind("XF86AudioLowerVolume",  run("wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-"),      { locked = true, repeating = true })
bind("XF86AudioMute",         run("wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle"),     { locked = true })
bind("XF86AudioMicMute",      run("wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle"),   { locked = true })
bind("XF86MonBrightnessUp",   run("brightnessctl -e4 -n2 set 5%+"),                  { locked = true, repeating = true })
bind("XF86MonBrightnessDown", run("brightnessctl -e4 -n2 set 5%-"),                  { locked = true, repeating = true })
bind("XF86AudioNext",         run("playerctl next"),       { locked = true })
bind("XF86AudioPlay",         run("playerctl play-pause"), { locked = true })
bind("XF86AudioPrev",         run("playerctl previous"),   { locked = true })

---------------- RULES ----------------
hl.window_rule({ name = "suppress-maximize", match = { class = ".*" }, suppress_event = "maximize" })
hl.window_rule({
    name = "fix-xwayland-drags",
    match = { class = "^$", title = "^$", xwayland = true, float = true, fullscreen = false, pin = false },
    no_focus = true,
})
for _, cls in ipairs({ "org.magmalinux.Store", "pavucontrol", "org.pulseaudio.pavucontrol", "nm-connection-editor", "magma-welcome", "blueman-manager" }) do
    hl.window_rule({ name = "float-" .. cls, match = { class = "^(" .. cls .. ")$" }, float = true })
end
hl.layer_rule({ name = "blur-waybar", match = { namespace = "^waybar$" }, blur = true })
hl.layer_rule({ name = "blur-rofi",   match = { namespace = "^rofi$" },   blur = true })
hl.layer_rule({ name = "blur-magma-shell", match = { namespace = "^gtk-layer-shell$" }, blur = true, ignore_alpha = 0.3 })

---------------- MAGMA MODE OVERRIDES ----------------
-- `magma-mode enable lite` writes performance tweaks here (no blur/animations).
pcall(dofile, "/etc/magma/hyprland/overrides.lua")

-- Your own additions: create ~/.config/hypr/user.lua
pcall(dofile, os.getenv("HOME") .. "/.config/hypr/user.lua")
