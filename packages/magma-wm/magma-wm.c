/*
 * magma-wm — the Magma Desktop compositor.
 *
 * Magma Linux's own Wayland compositor, built on the wlroots library
 * (its tinywl example was the starting point). It is not a fork of
 * Hyprland, Sway or any other desktop.
 *
 *   - floating windows with Magma title bars (server-side decorations),
 *     snapping, maximise, fullscreen, minimise
 *   - optional master/stack tiling per workspace (SUPER+T)
 *   - 9 workspaces, layer-shell (bar, dock, launcher, wallpaper, notifications)
 *   - XWayland, clipboard, drag and drop, screen capture (grim, portals),
 *     session lock (swaylock), idle (swayidle), output management (wlr-randr)
 *   - JSON IPC on $MAGMA_WM_SOCK for magma-shell and magmactl
 *
 * Config: ~/.config/magma-wm/config (default: /etc/xdg/magma-wm/config)
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#define _GNU_SOURCE
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <getopt.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include <cairo.h>
#include <drm_fourcc.h>
#include <libinput.h>
#include <pango/pangocairo.h>
#include <wayland-server-core.h>
#include <xkbcommon/xkbcommon.h>

#include <wlr/backend.h>
#include <wlr/backend/libinput.h>
#include <wlr/backend/session.h>
#include <wlr/interfaces/wlr_buffer.h>
#include <wlr/render/allocator.h>
#include <wlr/render/pixman.h>
#include <wlr/render/wlr_renderer.h>
#include <wlr/types/wlr_compositor.h>
#include <wlr/types/wlr_cursor.h>
#include <wlr/types/wlr_cursor_shape_v1.h>
#include <wlr/types/wlr_data_control_v1.h>
#include <wlr/types/wlr_data_device.h>
#include <wlr/types/wlr_export_dmabuf_v1.h>
#include <wlr/types/wlr_ext_data_control_v1.h>
#include <wlr/types/wlr_fractional_scale_v1.h>
#include <wlr/types/wlr_idle_inhibit_v1.h>
#include <wlr/types/wlr_idle_notify_v1.h>
#include <wlr/types/wlr_input_device.h>
#include <wlr/types/wlr_keyboard.h>
#include <wlr/types/wlr_layer_shell_v1.h>
#include <wlr/types/wlr_output.h>
#include <wlr/types/wlr_output_layout.h>
#include <wlr/types/wlr_output_management_v1.h>
#include <wlr/types/wlr_output_power_management_v1.h>
#include <wlr/types/wlr_pointer.h>
#include <wlr/types/wlr_pointer_constraints_v1.h>
#include <wlr/types/wlr_presentation_time.h>
#include <wlr/types/wlr_primary_selection.h>
#include <wlr/types/wlr_primary_selection_v1.h>
#include <wlr/types/wlr_relative_pointer_v1.h>
#include <wlr/types/wlr_scene.h>
#include <wlr/types/wlr_screencopy_v1.h>
#include <wlr/types/wlr_seat.h>
#include <wlr/types/wlr_server_decoration.h>
#include <wlr/types/wlr_session_lock_v1.h>
#include <wlr/types/wlr_single_pixel_buffer_v1.h>
#include <wlr/types/wlr_subcompositor.h>
#include <wlr/types/wlr_viewporter.h>
#include <wlr/types/wlr_xcursor_manager.h>
#include <wlr/types/wlr_xdg_activation_v1.h>
#include <wlr/types/wlr_xdg_decoration_v1.h>
#include <wlr/types/wlr_xdg_output_v1.h>
#include <wlr/types/wlr_xdg_shell.h>
#include <wlr/util/log.h>
#include <wlr/xcursor.h>
#include <wlr/xwayland.h>

#define VERSION "1.0.0"
#define NWS 9
#define MAX_BINDS 160
#define MAX_AUTOSTART 32

/* ------------------------------------------------------------------ types */

enum node_kind { NODE_VIEW = 1, NODE_TITLE, NODE_BORDER, NODE_LAYER, NODE_UNMANAGED, NODE_LOCK };

struct node_tag {               /* stored in wlr_scene_node.data */
	enum node_kind kind;
	void *ptr;
	uint32_t edges;             /* for NODE_BORDER */
};

enum cursor_mode { CUR_PASSTHROUGH, CUR_MOVE, CUR_RESIZE, CUR_BUTTON };

enum action {
	A_NONE, A_EXEC, A_CLOSE, A_KILL, A_MAXIMIZE, A_FULLSCREEN, A_MINIMIZE, A_TILING,
	A_FLOAT, A_WORKSPACE, A_MOVE_TO, A_WS_NEXT, A_WS_PREV, A_CYCLE, A_CYCLE_BACK,
	A_SNAP_LEFT, A_SNAP_RIGHT, A_SNAP_UP, A_SNAP_DOWN, A_CENTER, A_EXIT, A_RELOAD,
};

struct bind {
	uint32_t mods;
	xkb_keysym_t sym;
	bool super_tap;
	enum action action;
	int arg;
	char *cmd;
};

struct config {
	int border, title_h, gap;
	float active[4], inactive[4], title_bg[4], title_fg[4], urgent[4];
	char *font;
	char *kb_layout, *kb_variant, *kb_options, *kb_model;
	int repeat_rate, repeat_delay;
	bool tap, natural_scroll, focus_follows_mouse;
	struct bind binds[MAX_BINDS];
	int nbinds;
	char *autostart[MAX_AUTOSTART];
	int nautostart;
	char *path;
};

struct server;

struct output {
	struct wl_list link;
	struct server *server;
	struct wlr_output *wlr_output;
	struct wlr_scene_output *scene_output;
	struct wlr_box full, usable;
	struct wlr_scene_rect *lock_bg;
	struct wl_event_source *retry;   /* re-schedules a frame after a failed commit */
	struct wl_listener frame, request_state, destroy;
};

enum view_type { VIEW_XDG, VIEW_X11 };

struct view {
	struct wl_list link;            /* server.views, most recently focused first */
	struct server *server;
	enum view_type type;
	uint32_t id;
	struct wlr_xdg_toplevel *xdg;
	struct wlr_xwayland_surface *xsurface;
	struct wlr_xdg_toplevel_decoration_v1 *xdg_deco;

	struct wlr_scene_tree *tree;    /* frame origin */
	struct wlr_scene_tree *content; /* client surface(s) */
	struct wlr_scene_rect *border[4];
	struct wlr_scene_buffer *title;
	struct node_tag tag, title_tag, border_tag[4];

	bool mapped, ssd, minimized, maximized, fullscreen, floating_override, focused;
	int ws;
	int x, y, w, h;                 /* content box in layout coordinates */
	struct wlr_box saved;           /* content box before maximise/fullscreen/snap/tile */
	bool has_saved;
	int title_w, title_drawn_w;
	char *title_drawn;
	bool title_drawn_active;
	int hover_button;               /* 0 none, 1 close, 2 max, 3 min */

	struct wl_listener map, unmap, commit, destroy, request_move, request_resize,
		request_maximize, request_fullscreen, request_minimize, set_title, set_app_id;
	/* xwayland */
	struct wl_listener associate, dissociate, request_configure, request_activate, set_title_x;
	struct wl_listener deco_request_mode, deco_destroy;
};

struct unmanaged {
	struct server *server;
	struct wlr_xwayland_surface *xsurface;
	struct wlr_scene_tree *tree;
	struct node_tag tag;
	struct wl_listener associate, dissociate, map, unmap, destroy, request_configure, set_geometry;
};

struct layer {
	struct wl_list link;
	struct server *server;
	struct wlr_layer_surface_v1 *ls;
	struct wlr_scene_layer_surface_v1 *scene;
	struct wlr_scene_tree *popups;
	struct output *output;
	struct node_tag tag;
	bool mapped;
	struct wl_listener map, unmap, commit, destroy, new_popup;
};

struct popup {
	struct wlr_xdg_popup *xdg_popup;
	struct wlr_scene_tree *parent_tree;
	struct wl_listener commit, destroy;
};

struct keyboard {
	struct wl_list link;
	struct server *server;
	struct wlr_keyboard *wlr_keyboard;
	struct wl_listener modifiers, key, destroy;
};

struct ipc_client {
	struct wl_list link;
	struct server *server;
	int fd;
	struct wl_event_source *src;
	char buf[4096];
	size_t len;
	bool subscribed;
};

struct server {
	struct wl_display *display;
	struct wl_event_loop *loop;
	struct wlr_backend *backend;
	struct wlr_session *session;
	struct wlr_renderer *renderer;
	struct wlr_allocator *allocator;
	struct wlr_compositor *compositor;
	struct wlr_scene *scene;
	struct wlr_scene_output_layout *scene_layout;
	struct wlr_output_layout *output_layout;
	struct wl_list outputs;

	/* scene layers, bottom to top */
	struct wlr_scene_tree *l_bg, *l_bottom, *l_windows, *l_top, *l_fullscreen, *l_unmanaged,
		*l_overlay, *l_popups, *l_drag, *l_lock;
	struct wlr_scene_tree *ws_tree[NWS + 1], *ws_fs[NWS + 1];
	bool ws_tiling[NWS + 1];
	int ws;

	struct wlr_xdg_shell *xdg_shell;
	struct wlr_layer_shell_v1 *layer_shell;
	struct wlr_xwayland *xwayland;
	struct wlr_xdg_decoration_manager_v1 *xdg_deco_mgr;
	struct wlr_server_decoration_manager *kde_deco_mgr;
	struct wlr_output_manager_v1 *output_mgr;
	struct wlr_output_power_manager_v1 *power_mgr;
	struct wlr_idle_notifier_v1 *idle_notifier;
	struct wlr_idle_inhibit_manager_v1 *idle_inhibit;
	struct wlr_relative_pointer_manager_v1 *relative_pointer;
	struct wlr_pointer_constraints_v1 *constraints;
	struct wlr_pointer_constraint_v1 *active_constraint;
	struct wlr_xdg_activation_v1 *activation;
	struct wlr_session_lock_manager_v1 *lock_mgr;
	struct wlr_cursor_shape_manager_v1 *cursor_shape_mgr;

	struct wl_list views;
	struct wl_list layers;
	struct view *focused;
	struct layer *focused_layer;
	uint32_t next_id;

	struct wlr_cursor *cursor;
	struct wlr_xcursor_manager *cursor_mgr;
	struct wlr_seat *seat;
	struct wl_list keyboards;
	enum cursor_mode cursor_mode;
	struct view *grabbed;
	double grab_x, grab_y;
	struct wlr_box grab_box;
	uint32_t resize_edges;
	int pressed_button;             /* title bar button under press */
	bool super_tap;

	/* session lock */
	struct wlr_session_lock_v1 *lock;
	bool locked;
	struct wlr_surface *lock_focus;

	struct config cfg;
	struct wl_list ipc_clients;
	int ipc_fd;
	char ipc_path[256];
	struct wl_event_source *ipc_idle;

	struct wl_listener new_output, new_xdg_toplevel, new_xdg_popup, new_layer_surface,
		new_input, cursor_motion, cursor_motion_abs, cursor_button, cursor_axis, cursor_frame,
		request_cursor, pointer_focus_change, request_set_selection, request_set_primary,
		request_start_drag, start_drag, new_xdg_deco, new_kde_deco, xwayland_ready,
		new_xwayland_surface, output_layout_change, output_apply, output_test, power_set_mode,
		new_inhibitor, new_constraint, request_activate, new_lock, lock_new_surface,
		lock_unlock, lock_destroy, cursor_shape;
};

static struct server *g_server;

/* --------------------------------------------------------------- helpers */

static void *xcalloc(size_t n, size_t s) {
	void *p = calloc(n, s);
	if (!p) { perror("calloc"); abort(); }
	return p;
}

static void parse_color(const char *s, float out[4]) {
	unsigned r = 0, g = 0, b = 0, a = 255;
	if (*s == '#') s++;
	size_t n = strlen(s);
	if (n == 6) sscanf(s, "%02x%02x%02x", &r, &g, &b);
	else if (n == 8) sscanf(s, "%02x%02x%02x%02x", &r, &g, &b, &a);
	out[0] = r / 255.0f; out[1] = g / 255.0f; out[2] = b / 255.0f; out[3] = a / 255.0f;
	/* scene rects take premultiplied colours */
	out[0] *= out[3]; out[1] *= out[3]; out[2] *= out[3];
}

static void spawn(const char *cmd) {
	pid_t pid = fork();
	if (pid == 0) {
		setsid();
		sigset_t set;
		sigemptyset(&set);
		sigprocmask(SIG_SETMASK, &set, NULL);
		signal(SIGCHLD, SIG_DFL);
		signal(SIGPIPE, SIG_DFL);
		pid_t pid2 = fork();
		if (pid2 == 0) {
			execl("/bin/sh", "/bin/sh", "-c", cmd, (char *)NULL);
			_exit(127);
		}
		_exit(0);
	} else if (pid > 0) {
		waitpid(pid, NULL, 0);
	}
}

static const char *view_title(struct view *v) {
	const char *t = v->type == VIEW_XDG ? v->xdg->title : v->xsurface->title;
	return t ? t : "";
}

static const char *view_app_id(struct view *v) {
	const char *t = v->type == VIEW_XDG ? v->xdg->app_id : v->xsurface->class;
	return t ? t : "";
}

static struct wlr_surface *view_surface(struct view *v) {
	return v->type == VIEW_XDG ? v->xdg->base->surface : v->xsurface->surface;
}

static int deco_top(struct view *v) {
	return (v->ssd && !v->fullscreen) ? v->server->cfg.title_h + v->server->cfg.border : 0;
}

static int deco_side(struct view *v) {
	return (v->ssd && !v->fullscreen) ? v->server->cfg.border : 0;
}

static struct output *output_at(struct server *s, double x, double y) {
	struct wlr_output *o = wlr_output_layout_output_at(s->output_layout, x, y);
	if (!o) {
		if (wl_list_empty(&s->outputs)) return NULL;
		struct output *first = wl_container_of(s->outputs.next, first, link);
		return first;
	}
	struct output *out;
	wl_list_for_each(out, &s->outputs, link) {
		if (out->wlr_output == o) return out;
	}
	return NULL;
}

static struct output *view_output(struct view *v) {
	return output_at(v->server, v->x + v->w / 2.0, v->y + v->h / 2.0);
}

/* ------------------------------------------------------------ IPC events */

static void ipc_flush_event(void *data);

static void ipc_changed(struct server *s) {
	if (!s->ipc_idle && !wl_list_empty(&s->ipc_clients))
		s->ipc_idle = wl_event_loop_add_idle(s->loop, ipc_flush_event, s);
}

/* --------------------------------------------------------- text buffers */

struct text_buffer {
	struct wlr_buffer base;
	cairo_surface_t *surface;
};

static void text_buffer_destroy(struct wlr_buffer *b) {
	struct text_buffer *tb = wl_container_of(b, tb, base);
	cairo_surface_destroy(tb->surface);
	free(tb);
}

static bool text_buffer_begin(struct wlr_buffer *b, uint32_t flags, void **data,
		uint32_t *format, size_t *stride) {
	struct text_buffer *tb = wl_container_of(b, tb, base);
	if (flags & WLR_BUFFER_DATA_PTR_ACCESS_WRITE) return false;
	*data = cairo_image_surface_get_data(tb->surface);
	*format = DRM_FORMAT_ARGB8888;
	*stride = cairo_image_surface_get_stride(tb->surface);
	return true;
}

static void text_buffer_end(struct wlr_buffer *b) { (void)b; }

static const struct wlr_buffer_impl text_buffer_impl = {
	.destroy = text_buffer_destroy,
	.begin_data_ptr_access = text_buffer_begin,
	.end_data_ptr_access = text_buffer_end,
};

static void cairo_rgba(cairo_t *cr, const float c[4]) {
	/* config colours are premultiplied: undo for cairo */
	float a = c[3] > 0 ? c[3] : 1;
	cairo_set_source_rgba(cr, c[0] / a, c[1] / a, c[2] / a, c[3]);
}

/* Draws the Magma title bar: title on the left, three round buttons on the right. */
static void view_draw_title(struct view *v) {
	struct server *s = v->server;
	int w = v->w + 2 * s->cfg.border, h = s->cfg.title_h;
	if (w < 1) w = 1;
	const char *title = view_title(v);
	if (v->title_drawn && v->title_drawn_w == w && v->title_drawn_active == v->focused &&
			strcmp(v->title_drawn, title) == 0 && v->hover_button == v->title_w)
		return;
	free(v->title_drawn);
	v->title_drawn = strdup(title);
	v->title_drawn_w = w;
	v->title_drawn_active = v->focused;
	v->title_w = v->hover_button;

	cairo_surface_t *surf = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, w, h);
	cairo_t *cr = cairo_create(surf);
	/* background with rounded top corners */
	double r = 9;
	cairo_new_path(cr);
	cairo_arc(cr, r, r, r, M_PI, 1.5 * M_PI);
	cairo_arc(cr, w - r, r, r, 1.5 * M_PI, 2 * M_PI);
	cairo_line_to(cr, w, h);
	cairo_line_to(cr, 0, h);
	cairo_close_path(cr);
	cairo_rgba(cr, v->focused ? s->cfg.active : s->cfg.inactive);
	cairo_fill_preserve(cr);
	cairo_clip(cr);
	cairo_rectangle(cr, s->cfg.border, s->cfg.border, w - 2 * s->cfg.border, h);
	cairo_rgba(cr, s->cfg.title_bg);
	cairo_fill(cr);
	if (v->focused) {               /* lava accent line under the title */
		cairo_pattern_t *p = cairo_pattern_create_linear(0, 0, w, 0);
		cairo_pattern_add_color_stop_rgba(p, 0, 1.0, 0.42, 0.0, 0.9);
		cairo_pattern_add_color_stop_rgba(p, 1, 1.0, 0.69, 0.13, 0.9);
		cairo_set_source(cr, p);
		cairo_rectangle(cr, s->cfg.border, h - 2, w - 2 * s->cfg.border, 2);
		cairo_fill(cr);
		cairo_pattern_destroy(p);
	}
	cairo_reset_clip(cr);

	/* buttons: close (lava), maximise (gold), minimise (ash) */
	const double br = 6.5, cy = h / 2.0;
	const double colors[3][3] = {{0.93, 0.25, 0.20}, {1.0, 0.69, 0.13}, {0.55, 0.47, 0.44}};
	for (int i = 0; i < 3; i++) {
		double cx = w - s->cfg.border - 16 - i * 22;
		cairo_arc(cr, cx, cy, br, 0, 2 * M_PI);
		if (v->focused || v->hover_button == i + 1)
			cairo_set_source_rgba(cr, colors[i][0], colors[i][1], colors[i][2], 1);
		else
			cairo_set_source_rgba(cr, 0.35, 0.29, 0.27, 1);
		cairo_fill(cr);
		if (v->hover_button == i + 1) {
			cairo_set_source_rgba(cr, 0.08, 0.05, 0.04, 0.9);
			cairo_set_line_width(cr, 1.6);
			if (i == 0) {
				cairo_move_to(cr, cx - 3, cy - 3); cairo_line_to(cr, cx + 3, cy + 3);
				cairo_move_to(cr, cx + 3, cy - 3); cairo_line_to(cr, cx - 3, cy + 3);
			} else if (i == 1) {
				cairo_rectangle(cr, cx - 3, cy - 3, 6, 6);
			} else {
				cairo_move_to(cr, cx - 3.5, cy); cairo_line_to(cr, cx + 3.5, cy);
			}
			cairo_stroke(cr);
		}
	}

	/* title text */
	PangoLayout *pl = pango_cairo_create_layout(cr);
	PangoFontDescription *fd = pango_font_description_from_string(s->cfg.font);
	pango_layout_set_font_description(pl, fd);
	pango_layout_set_text(pl, title, -1);
	pango_layout_set_ellipsize(pl, PANGO_ELLIPSIZE_END);
	int avail = w - 2 * s->cfg.border - 14 - 80;
	if (avail < 10) avail = 10;
	pango_layout_set_width(pl, avail * PANGO_SCALE);
	int tw, th;
	pango_layout_get_pixel_size(pl, &tw, &th);
	cairo_move_to(cr, s->cfg.border + 12, (h - th) / 2.0);
	float fg[4];
	memcpy(fg, s->cfg.title_fg, sizeof fg);
	if (!v->focused) { fg[0] *= 0.62f; fg[1] *= 0.62f; fg[2] *= 0.62f; }
	cairo_rgba(cr, fg);
	pango_cairo_show_layout(cr, pl);
	pango_font_description_free(fd);
	g_object_unref(pl);
	cairo_destroy(cr);
	cairo_surface_flush(surf);

	struct text_buffer *tb = xcalloc(1, sizeof *tb);
	tb->surface = surf;
	wlr_buffer_init(&tb->base, &text_buffer_impl, w, h);
	wlr_scene_buffer_set_buffer(v->title, &tb->base);
	wlr_buffer_drop(&tb->base);
}

/* Lays out title bar and borders around the content box. */
static void view_update_deco(struct view *v) {
	struct server *s = v->server;
	bool show = v->ssd && !v->fullscreen;
	int b = s->cfg.border, t = s->cfg.title_h;
	wlr_scene_node_set_enabled(&v->title->node, show);
	for (int i = 0; i < 4; i++) wlr_scene_node_set_enabled(&v->border[i]->node, show && b > 0);
	wlr_scene_node_set_position(&v->content->node, deco_side(v), deco_top(v));
	if (!show) return;
	const float *c = v->focused ? s->cfg.active : s->cfg.inactive;
	int fw = v->w + 2 * b;
	/* left, right, bottom (top edge is part of the title bar) */
	wlr_scene_rect_set_size(v->border[0], b, v->h);
	wlr_scene_node_set_position(&v->border[0]->node, 0, t + b);
	wlr_scene_rect_set_size(v->border[1], b, v->h);
	wlr_scene_node_set_position(&v->border[1]->node, b + v->w, t + b);
	wlr_scene_rect_set_size(v->border[2], fw, b);
	wlr_scene_node_set_position(&v->border[2]->node, 0, t + b + v->h);
	wlr_scene_rect_set_size(v->border[3], fw, b);   /* gap between title and content */
	wlr_scene_node_set_position(&v->border[3]->node, 0, t);
	for (int i = 0; i < 4; i++) wlr_scene_rect_set_color(v->border[i], c);
	wlr_scene_node_set_position(&v->title->node, 0, 0);
	view_draw_title(v);
}

static void view_place_tree(struct view *v) {
	wlr_scene_node_set_position(&v->tree->node, v->x - deco_side(v), v->y - deco_top(v));
}

/* ------------------------------------------------------------ geometry */

static void view_send_size(struct view *v, int w, int h) {
	if (w < 1) w = 1;
	if (h < 1) h = 1;
	if (v->type == VIEW_XDG) {
		if (v->xdg->base->initialized) wlr_xdg_toplevel_set_size(v->xdg, w, h);
	} else {
		wlr_xwayland_surface_configure(v->xsurface, v->x, v->y, w, h);
	}
}

/* Sets the content box (layout coordinates). */
static void view_set_content(struct view *v, int x, int y, int w, int h) {
	v->x = x; v->y = y;
	if (v->type == VIEW_X11) { v->w = w; v->h = h; }
	view_place_tree(v);
	view_send_size(v, w, h);
	if (v->type == VIEW_XDG) { v->w = w; v->h = h; }
	view_update_deco(v);
}

/* Sets the outer frame box: content plus title bar and borders. */
static void view_set_frame(struct view *v, struct wlr_box f) {
	int s = deco_side(v), t = deco_top(v);
	view_set_content(v, f.x + s, f.y + t, f.width - 2 * s, f.height - t - s);
}

static struct wlr_box view_frame(struct view *v) {
	int s = deco_side(v), t = deco_top(v);
	return (struct wlr_box){v->x - s, v->y - t, v->w + 2 * s, v->h + t + s};
}

static void view_save(struct view *v) {
	if (v->has_saved) return;
	v->saved = (struct wlr_box){v->x, v->y, v->w, v->h};
	v->has_saved = true;
}

static void view_restore(struct view *v) {
	if (!v->has_saved) return;
	v->has_saved = false;
	view_set_content(v, v->saved.x, v->saved.y, v->saved.width, v->saved.height);
}

static bool view_is_tiled(struct view *v) {
	if (!v->server->ws_tiling[v->ws] || v->floating_override || v->fullscreen || v->minimized)
		return false;
	if (v->type == VIEW_XDG && v->xdg->parent) return false;   /* dialogs float */
	if (v->type == VIEW_X11 && (v->xsurface->modal || v->xsurface->parent)) return false;
	return true;
}

static void arrange_workspace(struct server *s, int ws);

static void arrange_all(struct server *s) {
	for (int i = 1; i <= NWS; i++) arrange_workspace(s, i);
}

/* Master/stack tiling for a workspace, and keeps maximised/fullscreen views sized. */
static void arrange_workspace(struct server *s, int ws) {
	struct view *v;
	int n = 0;
	wl_list_for_each(v, &s->views, link) {
		if (!v->mapped || v->ws != ws) continue;
		struct output *o = view_output(v);
		if (!o) continue;
		if (v->fullscreen) {
			view_set_content(v, o->full.x, o->full.y, o->full.width, o->full.height);
		} else if (v->maximized) {
			view_set_frame(v, o->usable);
		} else if (view_is_tiled(v)) {
			n++;
		}
	}
	if (!n || !s->ws_tiling[ws]) return;
	struct output *o = NULL;
	if (!wl_list_empty(&s->outputs)) o = wl_container_of(s->outputs.next, o, link);
	if (!o) return;
	int g = s->cfg.gap;
	struct wlr_box area = o->usable;
	area.x += g; area.y += g; area.width -= 2 * g; area.height -= 2 * g;
	int i = 0, mw = n > 1 ? (area.width - g) / 2 : area.width;
	int sh = n > 1 ? (area.height - (n - 2) * g) / (n - 1) : area.height;
	/* the most recently focused tiled view is the master */
	wl_list_for_each(v, &s->views, link) {
		if (!v->mapped || v->ws != ws || !view_is_tiled(v) || v->maximized) continue;
		view_save(v);
		struct wlr_box f;
		if (i == 0) f = (struct wlr_box){area.x, area.y, mw, area.height};
		else f = (struct wlr_box){area.x + mw + g, area.y + (i - 1) * (sh + g), area.width - mw - g, sh};
		view_set_frame(v, f);
		i++;
	}
}

/* ------------------------------------------------------------ focus */

static void view_set_activated(struct view *v, bool on) {
	v->focused = on;
	if (v->type == VIEW_XDG) wlr_xdg_toplevel_set_activated(v->xdg, on);
	else wlr_xwayland_surface_activate(v->xsurface, on);
	view_update_deco(v);
}

static void seat_focus_surface(struct server *s, struct wlr_surface *surface) {
	struct wlr_keyboard *kb = wlr_seat_get_keyboard(s->seat);
	if (!surface) { wlr_seat_keyboard_notify_clear_focus(s->seat); return; }
	if (kb) wlr_seat_keyboard_notify_enter(s->seat, surface, kb->keycodes, kb->num_keycodes, &kb->modifiers);
	else wlr_seat_keyboard_notify_enter(s->seat, surface, NULL, 0, NULL);
}

static void focus_view(struct view *v, bool raise) {
	if (!v) return;
	struct server *s = v->server;
	if (s->locked) return;
	if (s->focused_layer && s->focused_layer->ls->current.keyboard_interactive ==
			ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_EXCLUSIVE)
		return;
	if (v->minimized) {
		v->minimized = false;
		wlr_scene_node_set_enabled(&v->tree->node, true);
	}
	if (v->ws != s->ws) {
		extern void switch_workspace(struct server *, int);
		switch_workspace(s, v->ws);
	}
	if (s->focused && s->focused != v) view_set_activated(s->focused, false);
	s->focused = v;
	s->focused_layer = NULL;
	if (raise) wlr_scene_node_raise_to_top(&v->tree->node);
	wl_list_remove(&v->link);
	wl_list_insert(&s->views, &v->link);
	if (v->type == VIEW_X11) wlr_xwayland_surface_restack(v->xsurface, NULL, XCB_STACK_MODE_ABOVE);
	view_set_activated(v, true);
	if (view_surface(v)) seat_focus_surface(s, view_surface(v));
	ipc_changed(s);
}

/* Focus the most recent visible view on the current workspace (or nothing). */
static void focus_top(struct server *s) {
	struct view *v;
	wl_list_for_each(v, &s->views, link) {
		if (v->mapped && !v->minimized && v->ws == s->ws) { focus_view(v, false); return; }
	}
	if (s->focused) view_set_activated(s->focused, false);
	s->focused = NULL;
	if (!s->focused_layer) wlr_seat_keyboard_notify_clear_focus(s->seat);
	ipc_changed(s);
}

void switch_workspace(struct server *s, int ws) {
	if (ws < 1 || ws > NWS || ws == s->ws) return;
	s->ws = ws;
	for (int i = 1; i <= NWS; i++) {
		wlr_scene_node_set_enabled(&s->ws_tree[i]->node, i == ws);
		wlr_scene_node_set_enabled(&s->ws_fs[i]->node, i == ws);
	}
	if (!s->focused || s->focused->ws != ws) focus_top(s);
	ipc_changed(s);
}

static void view_move_to_ws(struct view *v, int ws) {
	if (ws < 1 || ws > NWS || ws == v->ws) return;
	struct server *s = v->server;
	int old = v->ws;
	v->ws = ws;
	wlr_scene_node_reparent(&v->tree->node, v->fullscreen ? s->ws_fs[ws] : s->ws_tree[ws]);
	if (s->focused == v) focus_top(s);
	arrange_workspace(s, old);
	arrange_workspace(s, ws);
	ipc_changed(s);
}

/* ------------------------------------------------------- window states */

static void view_set_maximized(struct view *v, bool on) {
	if (v->fullscreen || v->maximized == on) return;
	struct output *o = view_output(v);
	if (on) {
		view_save(v);
		v->maximized = true;
		if (o) view_set_frame(v, o->usable);
	} else {
		v->maximized = false;
		view_restore(v);
	}
	if (v->type == VIEW_XDG) wlr_xdg_toplevel_set_maximized(v->xdg, on);
	else wlr_xwayland_surface_set_maximized(v->xsurface, on, on);
	if (!on) arrange_workspace(v->server, v->ws);
	ipc_changed(v->server);
}

static void view_set_fullscreen(struct view *v, bool on) {
	if (v->fullscreen == on) return;
	struct server *s = v->server;
	struct output *o = view_output(v);
	if (on) {
		view_save(v);
		v->fullscreen = true;
		wlr_scene_node_reparent(&v->tree->node, s->ws_fs[v->ws]);
		if (o) view_set_content(v, o->full.x, o->full.y, o->full.width, o->full.height);
	} else {
		v->fullscreen = false;
		wlr_scene_node_reparent(&v->tree->node, s->ws_tree[v->ws]);
		view_restore(v);
		view_update_deco(v);
	}
	if (v->type == VIEW_XDG) wlr_xdg_toplevel_set_fullscreen(v->xdg, on);
	else wlr_xwayland_surface_set_fullscreen(v->xsurface, on);
	arrange_workspace(s, v->ws);
	ipc_changed(s);
}

static void view_minimize(struct view *v) {
	v->minimized = true;
	wlr_scene_node_set_enabled(&v->tree->node, false);
	if (v->type == VIEW_X11) wlr_xwayland_surface_set_minimized(v->xsurface, true);
	if (v->server->focused == v) {
		view_set_activated(v, false);
		v->server->focused = NULL;
		focus_top(v->server);
	}
	arrange_workspace(v->server, v->ws);
	ipc_changed(v->server);
}

static void view_close(struct view *v) {
	if (v->type == VIEW_XDG) wlr_xdg_toplevel_send_close(v->xdg);
	else wlr_xwayland_surface_close(v->xsurface);
}

static void view_snap(struct view *v, int dir) {
	struct output *o = view_output(v);
	if (!o || v->fullscreen) return;
	if (v->maximized) view_set_maximized(v, false);
	struct wlr_box u = o->usable, f;
	int g = v->server->cfg.gap;
	switch (dir) {
	case 0: f = (struct wlr_box){u.x + g, u.y + g, u.width / 2 - g - g / 2, u.height - 2 * g}; break;
	case 1: f = (struct wlr_box){u.x + u.width / 2 + g / 2, u.y + g, u.width / 2 - g - g / 2, u.height - 2 * g}; break;
	case 2: view_set_maximized(v, true); return;
	default: view_restore(v); return;
	}
	view_save(v);
	view_set_frame(v, f);
}

static void view_center(struct view *v) {
	struct output *o = output_at(v->server, v->server->cursor->x, v->server->cursor->y);
	if (!o) return;
	struct wlr_box f = view_frame(v), u = o->usable;
	if (f.width > u.width) f.width = u.width;
	if (f.height > u.height) f.height = u.height;
	f.x = u.x + (u.width - f.width) / 2;
	f.y = u.y + (u.height - f.height) / 2;
	int s = deco_side(v), t = deco_top(v);
	v->x = f.x + s; v->y = f.y + t;
	view_place_tree(v);
	if (v->type == VIEW_X11) wlr_xwayland_surface_configure(v->xsurface, v->x, v->y, v->w, v->h);
}

/* ------------------------------------------------------------ views */

static struct view *view_create(struct server *s, enum view_type type) {
	struct view *v = xcalloc(1, sizeof *v);
	v->server = s;
	v->type = type;
	v->id = ++s->next_id;
	v->ws = s->ws;
	v->tree = wlr_scene_tree_create(s->ws_tree[v->ws]);
	v->tag = (struct node_tag){NODE_VIEW, v, 0};
	v->tree->node.data = &v->tag;
	v->title = wlr_scene_buffer_create(v->tree, NULL);
	v->title_tag = (struct node_tag){NODE_TITLE, v, 0};
	v->title->node.data = &v->title_tag;
	static const uint32_t edges[4] = {WLR_EDGE_LEFT, WLR_EDGE_RIGHT, WLR_EDGE_BOTTOM, WLR_EDGE_TOP};
	for (int i = 0; i < 4; i++) {
		v->border[i] = wlr_scene_rect_create(v->tree, 1, 1, s->cfg.inactive);
		v->border_tag[i] = (struct node_tag){NODE_BORDER, v, edges[i]};
		v->border[i]->node.data = &v->border_tag[i];
		wlr_scene_node_set_enabled(&v->border[i]->node, false);
	}
	wlr_scene_node_set_enabled(&v->title->node, false);
	wlr_scene_node_set_enabled(&v->tree->node, false);
	v->hover_button = 0;
	v->title_w = -1;
	return v;
}

static void view_mapped(struct view *v) {
	struct server *s = v->server;
	v->mapped = true;
	v->ws = s->ws;
	wlr_scene_node_reparent(&v->tree->node, s->ws_tree[v->ws]);
	wlr_scene_node_set_enabled(&v->tree->node, true);
	wl_list_insert(&s->views, &v->link);
	/* initial placement: centred on the output under the cursor */
	if (v->type == VIEW_XDG) {
		struct wlr_box *g = &v->xdg->base->geometry;
		v->w = g->width > 0 ? g->width : 640;
		v->h = g->height > 0 ? g->height : 480;
	}
	struct output *o = output_at(s, s->cursor->x, s->cursor->y);
	bool x11_positioned = v->type == VIEW_X11 && (v->xsurface->x != 0 || v->xsurface->y != 0);
	if (x11_positioned) {
		v->x = v->xsurface->x; v->y = v->xsurface->y;
		/* keep the title bar out from under the panels (Wine places windows at 0,0) */
		if (o) {
			struct wlr_box u = o->usable;
			int nx = v->x, ny = v->y;
			if (nx - deco_side(v) < u.x) nx = u.x + deco_side(v);
			if (ny - deco_top(v) < u.y) ny = u.y + deco_top(v);
			if (nx != v->x || ny != v->y) {
				v->x = nx; v->y = ny;
				wlr_xwayland_surface_configure(v->xsurface, v->x, v->y, v->w, v->h);
			}
		}
		view_place_tree(v);
	} else if (o) {
		/* clamp very large windows to the usable area */
		struct wlr_box u = o->usable;
		int maxw = u.width - 2 * deco_side(v) - 2 * s->cfg.gap;
		int maxh = u.height - deco_top(v) - deco_side(v) - 2 * s->cfg.gap;
		if (v->w > maxw || v->h > maxh) {
			int nw = v->w > maxw ? maxw : v->w, nh = v->h > maxh ? maxh : v->h;
			v->x = u.x; v->y = u.y;
			view_set_content(v, v->x, v->y, nw, nh);
		}
		view_center(v);
	}
	view_update_deco(v);
	if (v->type == VIEW_XDG && (v->xdg->requested.fullscreen)) view_set_fullscreen(v, true);
	else if (v->type == VIEW_XDG && v->xdg->requested.maximized) view_set_maximized(v, true);
	if (v->type == VIEW_X11 && v->xsurface->fullscreen) view_set_fullscreen(v, true);
	arrange_workspace(s, v->ws);
	focus_view(v, true);
	ipc_changed(s);
}

static void view_unmapped(struct view *v) {
	struct server *s = v->server;
	if (s->grabbed == v) { s->cursor_mode = CUR_PASSTHROUGH; s->grabbed = NULL; }
	v->mapped = false;
	wlr_scene_node_set_enabled(&v->tree->node, false);
	wl_list_remove(&v->link);
	wl_list_init(&v->link);
	if (s->focused == v) {
		s->focused = NULL;
		focus_top(s);
	}
	arrange_workspace(s, v->ws);
	ipc_changed(s);
}

static void view_destroy_common(struct view *v) {
	free(v->title_drawn);
	wlr_scene_node_destroy(&v->tree->node);
	free(v);
}

/* ---- xdg toplevels */

static void xdg_update_ssd(struct view *v) {
	bool ssd = false;
	if (v->xdg_deco) {
		/* magma-wm always answers "server side": once the client has the object, we draw */
		ssd = true;
	} else if (v->server->kde_deco_mgr) {
		struct wlr_server_decoration *d;
		wl_list_for_each(d, &v->server->kde_deco_mgr->decorations, link) {
			if (d->surface == v->xdg->base->surface)
				ssd = d->mode == WLR_SERVER_DECORATION_MANAGER_MODE_SERVER;
		}
	}
	if (ssd != v->ssd) {
		v->ssd = ssd;
		if (v->mapped && (v->maximized || view_is_tiled(v))) {
			arrange_workspace(v->server, v->ws);
		} else if (v->mapped && !v->fullscreen) {
			/* the title bar appeared after placement: keep it below panels */
			struct output *o = view_output(v);
			if (o && v->y - deco_top(v) < o->usable.y) v->y = o->usable.y + deco_top(v);
			if (v->type == VIEW_X11) wlr_xwayland_surface_configure(v->xsurface, v->x, v->y, v->w, v->h);
		}
		view_place_tree(v);
		view_update_deco(v);
	}
}

static void xdg_map(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, map);
	xdg_update_ssd(v);
	view_mapped(v);
}

static void xdg_unmap(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, unmap);
	view_unmapped(v);
}

static void xdg_commit(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, commit);
	if (v->xdg->base->initial_commit) {
		wlr_xdg_toplevel_set_wm_capabilities(v->xdg, WLR_XDG_TOPLEVEL_WM_CAPABILITIES_MAXIMIZE |
			WLR_XDG_TOPLEVEL_WM_CAPABILITIES_FULLSCREEN | WLR_XDG_TOPLEVEL_WM_CAPABILITIES_MINIMIZE);
		if (v->xdg_deco)
			wlr_xdg_toplevel_decoration_v1_set_mode(v->xdg_deco,
				WLR_XDG_TOPLEVEL_DECORATION_V1_MODE_SERVER_SIDE);
		wlr_xdg_toplevel_set_size(v->xdg, 0, 0);
		return;
	}
	if (!v->mapped) return;
	struct wlr_box *g = &v->xdg->base->geometry;
	if (g->width != v->w || g->height != v->h) {
		/* client picked its own size (or resized): follow it */
		if (v->server->cursor_mode == CUR_RESIZE && v->server->grabbed == v &&
				(v->server->resize_edges & (WLR_EDGE_LEFT | WLR_EDGE_TOP))) {
			struct wlr_box *gb = &v->server->grab_box;
			if (v->server->resize_edges & WLR_EDGE_LEFT) v->x = gb->x + gb->width - g->width;
			if (v->server->resize_edges & WLR_EDGE_TOP) v->y = gb->y + gb->height - g->height;
			view_place_tree(v);
		}
		v->w = g->width;
		v->h = g->height;
		view_update_deco(v);
	}
	xdg_update_ssd(v);
}

static void xdg_destroy(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, destroy);
	wl_list_remove(&v->map.link);
	wl_list_remove(&v->unmap.link);
	wl_list_remove(&v->commit.link);
	wl_list_remove(&v->destroy.link);
	wl_list_remove(&v->request_move.link);
	wl_list_remove(&v->request_resize.link);
	wl_list_remove(&v->request_maximize.link);
	wl_list_remove(&v->request_fullscreen.link);
	wl_list_remove(&v->request_minimize.link);
	wl_list_remove(&v->set_title.link);
	wl_list_remove(&v->set_app_id.link);
	if (v->xdg_deco) {
		wl_list_remove(&v->deco_request_mode.link);
		wl_list_remove(&v->deco_destroy.link);
	}
	view_destroy_common(v);
}

static void begin_interactive(struct view *v, enum cursor_mode mode, uint32_t edges) {
	struct server *s = v->server;
	if (v->fullscreen) return;
	if (mode == CUR_MOVE && v->maximized) {
		/* drag a maximised window: restore it under the cursor */
		double rx = (s->cursor->x - v->x) / (double)(v->w ? v->w : 1);
		view_set_maximized(v, false);
		v->x = s->cursor->x - rx * v->w;
		v->y = s->cursor->y - deco_top(v) / 2;
		view_place_tree(v);
	}
	if (view_is_tiled(v)) {
		v->floating_override = true;    /* dragging a tiled window floats it */
		view_restore(v);
		arrange_workspace(s, v->ws);
	}
	s->grabbed = v;
	s->cursor_mode = mode;
	if (mode == CUR_MOVE) {
		s->grab_x = s->cursor->x - v->x;
		s->grab_y = s->cursor->y - v->y;
	} else {
		s->grab_box = (struct wlr_box){v->x, v->y, v->w, v->h};
		s->grab_x = s->cursor->x;
		s->grab_y = s->cursor->y;
		s->resize_edges = edges;
	}
	v->has_saved = false;
}

static void xdg_request_move(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_move);
	begin_interactive(v, CUR_MOVE, 0);
}

static void xdg_request_resize(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_resize);
	struct wlr_xdg_toplevel_resize_event *e = data;
	begin_interactive(v, CUR_RESIZE, e->edges);
}

static void xdg_request_maximize(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_maximize);
	if (!v->xdg->base->initialized) return;
	if (v->mapped) view_set_maximized(v, v->xdg->requested.maximized);
	wlr_xdg_surface_schedule_configure(v->xdg->base);
}

static void xdg_request_fullscreen(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_fullscreen);
	if (!v->xdg->base->initialized) return;
	if (v->mapped) view_set_fullscreen(v, v->xdg->requested.fullscreen);
	wlr_xdg_surface_schedule_configure(v->xdg->base);
}

static void xdg_request_minimize(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_minimize);
	if (v->mapped) view_minimize(v);
	else if (v->xdg->base->initialized) wlr_xdg_surface_schedule_configure(v->xdg->base);
}

static void xdg_set_title(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, set_title);
	if (v->mapped) view_update_deco(v);
	ipc_changed(v->server);
}

static void xdg_set_app_id(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, set_app_id);
	ipc_changed(v->server);
}

static void new_xdg_toplevel(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_xdg_toplevel);
	struct wlr_xdg_toplevel *t = data;
	struct view *v = view_create(s, VIEW_XDG);
	v->xdg = t;
	v->content = wlr_scene_xdg_surface_create(v->tree, t->base);
	t->base->data = v->content;
	wl_list_init(&v->link);
	v->map.notify = xdg_map;
	wl_signal_add(&t->base->surface->events.map, &v->map);
	v->unmap.notify = xdg_unmap;
	wl_signal_add(&t->base->surface->events.unmap, &v->unmap);
	v->commit.notify = xdg_commit;
	wl_signal_add(&t->base->surface->events.commit, &v->commit);
	v->destroy.notify = xdg_destroy;
	wl_signal_add(&t->events.destroy, &v->destroy);
	v->request_move.notify = xdg_request_move;
	wl_signal_add(&t->events.request_move, &v->request_move);
	v->request_resize.notify = xdg_request_resize;
	wl_signal_add(&t->events.request_resize, &v->request_resize);
	v->request_maximize.notify = xdg_request_maximize;
	wl_signal_add(&t->events.request_maximize, &v->request_maximize);
	v->request_fullscreen.notify = xdg_request_fullscreen;
	wl_signal_add(&t->events.request_fullscreen, &v->request_fullscreen);
	v->request_minimize.notify = xdg_request_minimize;
	wl_signal_add(&t->events.request_minimize, &v->request_minimize);
	v->set_title.notify = xdg_set_title;
	wl_signal_add(&t->events.set_title, &v->set_title);
	v->set_app_id.notify = xdg_set_app_id;
	wl_signal_add(&t->events.set_app_id, &v->set_app_id);
}

/* ---- xdg decorations */

static struct view *view_for_xdg(struct server *s, struct wlr_xdg_toplevel *t) {
	struct wlr_scene_tree *content = t->base->data;
	if (!content) return NULL;
	struct wlr_scene_tree *tree = content->node.parent;
	if (!tree || !tree->node.data) return NULL;
	struct node_tag *tag = tree->node.data;
	return tag->kind == NODE_VIEW ? tag->ptr : NULL;
}

static void deco_request_mode(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, deco_request_mode);
	if (v->xdg->base->initialized)
		wlr_xdg_toplevel_decoration_v1_set_mode(v->xdg_deco, WLR_XDG_TOPLEVEL_DECORATION_V1_MODE_SERVER_SIDE);
}

static void deco_destroy(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, deco_destroy);
	wl_list_remove(&v->deco_request_mode.link);
	wl_list_remove(&v->deco_destroy.link);
	v->xdg_deco = NULL;
	xdg_update_ssd(v);
}

static void new_xdg_deco(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_xdg_deco);
	struct wlr_xdg_toplevel_decoration_v1 *d = data;
	struct view *v = view_for_xdg(s, d->toplevel);
	if (!v) return;
	v->xdg_deco = d;
	v->deco_request_mode.notify = deco_request_mode;
	wl_signal_add(&d->events.request_mode, &v->deco_request_mode);
	v->deco_destroy.notify = deco_destroy;
	wl_signal_add(&d->events.destroy, &v->deco_destroy);
	if (v->xdg->base->initialized)
		wlr_xdg_toplevel_decoration_v1_set_mode(d, WLR_XDG_TOPLEVEL_DECORATION_V1_MODE_SERVER_SIDE);
	if (v->mapped) xdg_update_ssd(v);
}

static void new_kde_deco(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_kde_deco);
	struct wlr_server_decoration *d = data;
	struct view *v;
	wl_list_for_each(v, &s->views, link) {
		if (v->type == VIEW_XDG && v->xdg->base->surface == d->surface) xdg_update_ssd(v);
	}
}

/* ---- xdg popups */

static void popup_commit(struct wl_listener *l, void *data) {
	struct popup *p = wl_container_of(l, p, commit);
	if (!p->xdg_popup->base->initial_commit) return;
	/* keep menus on screen */
	struct wlr_scene_tree *ptree = p->parent_tree;
	if (ptree) {
		int lx, ly;
		wlr_scene_node_coords(&ptree->node, &lx, &ly);
		struct output *o = output_at(g_server, lx, ly);
		if (o) {
			struct wlr_box box = o->full;
			box.x -= lx; box.y -= ly;
			wlr_xdg_popup_unconstrain_from_box(p->xdg_popup, &box);
		}
	}
	wlr_xdg_surface_schedule_configure(p->xdg_popup->base);
}

static void popup_destroy(struct wl_listener *l, void *data) {
	struct popup *p = wl_container_of(l, p, destroy);
	wl_list_remove(&p->commit.link);
	wl_list_remove(&p->destroy.link);
	free(p);
}

static void popup_track(struct wlr_xdg_popup *xp, struct wlr_scene_tree *parent_tree) {
	struct popup *p = xcalloc(1, sizeof *p);
	p->xdg_popup = xp;
	p->parent_tree = parent_tree;
	xp->base->data = wlr_scene_xdg_surface_create(parent_tree, xp->base);
	p->commit.notify = popup_commit;
	wl_signal_add(&xp->base->surface->events.commit, &p->commit);
	p->destroy.notify = popup_destroy;
	wl_signal_add(&xp->events.destroy, &p->destroy);
}

static void new_xdg_popup(struct wl_listener *l, void *data) {
	struct wlr_xdg_popup *xp = data;
	/* Popups of layer surfaces (bar/dock tooltips and menus) are created without a parent;
	 * the parent is set later by zwlr_layer_surface_v1.get_popup -> layer_new_popup. */
	if (!xp->parent) return;
	struct wlr_xdg_surface *parent = wlr_xdg_surface_try_from_wlr_surface(xp->parent);
	struct wlr_scene_tree *parent_tree = parent ? parent->data : NULL;
	if (!parent_tree) {
		struct wlr_layer_surface_v1 *ls = wlr_layer_surface_v1_try_from_wlr_surface(xp->parent);
		if (ls && ls->data) parent_tree = ((struct layer *)ls->data)->popups;
	}
	if (parent_tree) popup_track(xp, parent_tree);
}

/* ---- xwayland */

static void x11_set_title(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, set_title_x);
	if (v->mapped) view_update_deco(v);
	ipc_changed(v->server);
}

static void x11_map(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, map);
	struct wlr_xwayland_surface *xs = v->xsurface;
	v->content = wlr_scene_subsurface_tree_create(v->tree, xs->surface);
	v->w = xs->width; v->h = xs->height;
	v->ssd = xs->decorations == WLR_XWAYLAND_SURFACE_DECORATIONS_ALL;
	view_mapped(v);
}

static void x11_unmap(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, unmap);
	view_unmapped(v);
	if (v->content) { wlr_scene_node_destroy(&v->content->node); v->content = NULL; }
}

static void x11_commit(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, commit);
	struct wlr_xwayland_surface *xs = v->xsurface;
	if (v->mapped && xs->surface && (xs->surface->current.width != v->w ||
			xs->surface->current.height != v->h) && v->server->cursor_mode != CUR_RESIZE) {
		v->w = xs->surface->current.width;
		v->h = xs->surface->current.height;
		view_update_deco(v);
	}
}

static void x11_associate(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, associate);
	v->map.notify = x11_map;
	wl_signal_add(&v->xsurface->surface->events.map, &v->map);
	v->unmap.notify = x11_unmap;
	wl_signal_add(&v->xsurface->surface->events.unmap, &v->unmap);
	v->commit.notify = x11_commit;
	wl_signal_add(&v->xsurface->surface->events.commit, &v->commit);
}

static void x11_dissociate(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, dissociate);
	wl_list_remove(&v->map.link);
	wl_list_remove(&v->unmap.link);
	wl_list_remove(&v->commit.link);
}

static void x11_request_configure(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_configure);
	struct wlr_xwayland_surface_configure_event *e = data;
	if (!v->mapped) {
		wlr_xwayland_surface_configure(v->xsurface, e->x, e->y, e->width, e->height);
		return;
	}
	if (v->maximized || v->fullscreen || view_is_tiled(v)) {
		view_send_size(v, v->w, v->h);
		return;
	}
	v->w = e->width; v->h = e->height;
	wlr_xwayland_surface_configure(v->xsurface, v->x, v->y, e->width, e->height);
	view_update_deco(v);
}

static void x11_request_activate(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_activate);
	if (v->mapped) focus_view(v, true);
}

static void x11_request_move(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_move);
	if (v->mapped) begin_interactive(v, CUR_MOVE, 0);
}

static void x11_request_resize(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_resize);
	struct wlr_xwayland_resize_event *e = data;
	if (v->mapped) begin_interactive(v, CUR_RESIZE, e->edges);
}

static void x11_request_maximize(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_maximize);
	if (v->mapped) view_set_maximized(v, !v->maximized);
}

static void x11_request_fullscreen(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_fullscreen);
	if (v->mapped) view_set_fullscreen(v, v->xsurface->fullscreen);
}

static void x11_request_minimize(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, request_minimize);
	struct wlr_xwayland_minimize_event *e = data;
	if (v->mapped && e->minimize) view_minimize(v);
}

static void x11_destroy(struct wl_listener *l, void *data) {
	struct view *v = wl_container_of(l, v, destroy);
	wl_list_remove(&v->associate.link);
	wl_list_remove(&v->dissociate.link);
	wl_list_remove(&v->destroy.link);
	wl_list_remove(&v->request_configure.link);
	wl_list_remove(&v->request_activate.link);
	wl_list_remove(&v->request_move.link);
	wl_list_remove(&v->request_resize.link);
	wl_list_remove(&v->request_maximize.link);
	wl_list_remove(&v->request_fullscreen.link);
	wl_list_remove(&v->request_minimize.link);
	wl_list_remove(&v->set_title_x.link);
	view_destroy_common(v);
}

/* override-redirect X11 windows: menus, tooltips, splash screens */
static void um_map(struct wl_listener *l, void *data) {
	struct unmanaged *u = wl_container_of(l, u, map);
	u->tree = wlr_scene_subsurface_tree_create(u->server->l_unmanaged, u->xsurface->surface);
	u->tag = (struct node_tag){NODE_UNMANAGED, u, 0};
	u->tree->node.data = &u->tag;
	wlr_scene_node_set_position(&u->tree->node, u->xsurface->x, u->xsurface->y);
	if (wlr_xwayland_surface_override_redirect_wants_focus(u->xsurface))
		seat_focus_surface(u->server, u->xsurface->surface);
}

static void um_unmap(struct wl_listener *l, void *data) {
	struct unmanaged *u = wl_container_of(l, u, unmap);
	if (u->tree) { wlr_scene_node_destroy(&u->tree->node); u->tree = NULL; }
	struct server *s = u->server;
	if (s->seat->keyboard_state.focused_surface == u->xsurface->surface) {
		if (s->focused && view_surface(s->focused)) seat_focus_surface(s, view_surface(s->focused));
		else focus_top(s);
	}
}

static void um_set_geometry(struct wl_listener *l, void *data) {
	struct unmanaged *u = wl_container_of(l, u, set_geometry);
	if (u->tree) wlr_scene_node_set_position(&u->tree->node, u->xsurface->x, u->xsurface->y);
}

static void um_request_configure(struct wl_listener *l, void *data) {
	struct unmanaged *u = wl_container_of(l, u, request_configure);
	struct wlr_xwayland_surface_configure_event *e = data;
	wlr_xwayland_surface_configure(u->xsurface, e->x, e->y, e->width, e->height);
}

static void um_associate(struct wl_listener *l, void *data) {
	struct unmanaged *u = wl_container_of(l, u, associate);
	u->map.notify = um_map;
	wl_signal_add(&u->xsurface->surface->events.map, &u->map);
	u->unmap.notify = um_unmap;
	wl_signal_add(&u->xsurface->surface->events.unmap, &u->unmap);
}

static void um_dissociate(struct wl_listener *l, void *data) {
	struct unmanaged *u = wl_container_of(l, u, dissociate);
	wl_list_remove(&u->map.link);
	wl_list_remove(&u->unmap.link);
}

static void um_destroy(struct wl_listener *l, void *data) {
	struct unmanaged *u = wl_container_of(l, u, destroy);
	wl_list_remove(&u->associate.link);
	wl_list_remove(&u->dissociate.link);
	wl_list_remove(&u->destroy.link);
	wl_list_remove(&u->request_configure.link);
	wl_list_remove(&u->set_geometry.link);
	free(u);
}

static void new_xwayland_surface(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_xwayland_surface);
	struct wlr_xwayland_surface *xs = data;
	if (xs->override_redirect) {
		struct unmanaged *u = xcalloc(1, sizeof *u);
		u->server = s;
		u->xsurface = xs;
		u->associate.notify = um_associate;
		wl_signal_add(&xs->events.associate, &u->associate);
		u->dissociate.notify = um_dissociate;
		wl_signal_add(&xs->events.dissociate, &u->dissociate);
		u->destroy.notify = um_destroy;
		wl_signal_add(&xs->events.destroy, &u->destroy);
		u->request_configure.notify = um_request_configure;
		wl_signal_add(&xs->events.request_configure, &u->request_configure);
		u->set_geometry.notify = um_set_geometry;
		wl_signal_add(&xs->events.set_geometry, &u->set_geometry);
		return;
	}
	struct view *v = view_create(s, VIEW_X11);
	v->xsurface = xs;
	wl_list_init(&v->link);
	v->associate.notify = x11_associate;
	wl_signal_add(&xs->events.associate, &v->associate);
	v->dissociate.notify = x11_dissociate;
	wl_signal_add(&xs->events.dissociate, &v->dissociate);
	v->destroy.notify = x11_destroy;
	wl_signal_add(&xs->events.destroy, &v->destroy);
	v->request_configure.notify = x11_request_configure;
	wl_signal_add(&xs->events.request_configure, &v->request_configure);
	v->request_activate.notify = x11_request_activate;
	wl_signal_add(&xs->events.request_activate, &v->request_activate);
	v->request_move.notify = x11_request_move;
	wl_signal_add(&xs->events.request_move, &v->request_move);
	v->request_resize.notify = x11_request_resize;
	wl_signal_add(&xs->events.request_resize, &v->request_resize);
	v->request_maximize.notify = x11_request_maximize;
	wl_signal_add(&xs->events.request_maximize, &v->request_maximize);
	v->request_fullscreen.notify = x11_request_fullscreen;
	wl_signal_add(&xs->events.request_fullscreen, &v->request_fullscreen);
	v->request_minimize.notify = x11_request_minimize;
	wl_signal_add(&xs->events.request_minimize, &v->request_minimize);
	v->set_title_x.notify = x11_set_title;
	wl_signal_add(&xs->events.set_title, &v->set_title_x);
}

static void xwayland_ready(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, xwayland_ready);
	wlr_xwayland_set_seat(s->xwayland, s->seat);
	struct wlr_xcursor *xc = wlr_xcursor_manager_get_xcursor(s->cursor_mgr, "default", 1);
	if (xc) {
		struct wlr_xcursor_image *img = xc->images[0];
		wlr_xwayland_set_cursor(s->xwayland, wlr_xcursor_image_get_buffer(img), img->hotspot_x, img->hotspot_y);
	}
}

/* ------------------------------------------------------------ layer shell */

static void arrange_layers(struct output *o) {
	struct server *s = o->server;
	struct wlr_box full;
	wlr_output_layout_get_box(s->output_layout, o->wlr_output, &full);
	struct wlr_box usable = full;
	o->full = full;
	/* exclusive surfaces first, then the rest, top layers first */
	for (int pass = 0; pass < 2; pass++) {
		for (int ly = ZWLR_LAYER_SHELL_V1_LAYER_OVERLAY; ly >= 0; ly--) {
			struct layer *L;
			wl_list_for_each(L, &s->layers, link) {
				if (L->output != o || !L->ls->initialized) continue;
				if ((int)L->ls->current.layer != ly) continue;
				bool excl = L->ls->current.exclusive_zone > 0;
				if ((pass == 0) != excl) continue;
				wlr_scene_layer_surface_v1_configure(L->scene, &full, &usable);
				wlr_scene_node_set_position(&L->popups->node, L->scene->tree->node.x, L->scene->tree->node.y);
			}
		}
	}
	bool changed = memcmp(&usable, &o->usable, sizeof usable) != 0;
	o->usable = usable;
	if (!changed) return;
	/* a panel appeared or moved: keep floating windows' title bars reachable */
	struct view *v;
	wl_list_for_each(v, &s->views, link) {
		if (!v->mapped || v->maximized || v->fullscreen || view_is_tiled(v) || view_output(v) != o) continue;
		struct wlr_box f = view_frame(v);
		int ny = f.y;
		if (f.y + f.height > usable.y + usable.height) ny = usable.y + usable.height - f.height;
		if (ny < usable.y) ny = usable.y;
		if (ny != f.y) {
			v->y += ny - f.y;
			view_place_tree(v);
			if (v->type == VIEW_X11) wlr_xwayland_surface_configure(v->xsurface, v->x, v->y, v->w, v->h);
		}
	}
	arrange_all(s);
}

static struct wlr_scene_tree *layer_tree(struct server *s, enum zwlr_layer_shell_v1_layer ly) {
	switch (ly) {
	case ZWLR_LAYER_SHELL_V1_LAYER_BACKGROUND: return s->l_bg;
	case ZWLR_LAYER_SHELL_V1_LAYER_BOTTOM: return s->l_bottom;
	case ZWLR_LAYER_SHELL_V1_LAYER_TOP: return s->l_top;
	default: return s->l_overlay;
	}
}

static void layer_focus_update(struct server *s) {
	/* the topmost mapped layer surface that wants the keyboard gets it */
	struct layer *best = NULL, *L;
	wl_list_for_each(L, &s->layers, link) {
		if (!L->mapped) continue;
		enum zwlr_layer_surface_v1_keyboard_interactivity ki = L->ls->current.keyboard_interactive;
		if (ki == ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_EXCLUSIVE &&
				L->ls->current.layer >= ZWLR_LAYER_SHELL_V1_LAYER_TOP) {
			if (!best || L->ls->current.layer > best->ls->current.layer) best = L;
		}
	}
	if (best) {
		s->focused_layer = best;
		if (!s->locked) seat_focus_surface(s, best->ls->surface);
	} else if (s->focused_layer && (!s->focused_layer->mapped ||
			s->focused_layer->ls->current.keyboard_interactive == ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_NONE)) {
		s->focused_layer = NULL;
		if (s->focused && view_surface(s->focused)) seat_focus_surface(s, view_surface(s->focused));
		else focus_top(s);
	}
}

static void layer_map(struct wl_listener *l, void *data) {
	struct layer *L = wl_container_of(l, L, map);
	L->mapped = true;
	arrange_layers(L->output);
	layer_focus_update(L->server);
}

static void layer_unmap(struct wl_listener *l, void *data) {
	struct layer *L = wl_container_of(l, L, unmap);
	L->mapped = false;
	if (L->server->focused_layer == L) L->server->focused_layer = NULL;
	if (L->output) arrange_layers(L->output);
	layer_focus_update(L->server);
	struct server *s = L->server;
	if (!s->focused_layer && s->focused && view_surface(s->focused)) seat_focus_surface(s, view_surface(s->focused));
}

static void layer_commit(struct wl_listener *l, void *data) {
	struct layer *L = wl_container_of(l, L, commit);
	if (!L->output) return;
	struct wlr_layer_surface_v1 *ls = L->ls;
	if (ls->current.committed & WLR_LAYER_SURFACE_V1_STATE_LAYER) {
		wlr_scene_node_reparent(&L->scene->tree->node, layer_tree(L->server, ls->current.layer));
	}
	if (ls->initial_commit || ls->current.committed) {
		arrange_layers(L->output);
		if (L->mapped) layer_focus_update(L->server);
	}
}

static void layer_destroy(struct wl_listener *l, void *data) {
	struct layer *L = wl_container_of(l, L, destroy);
	wl_list_remove(&L->link);
	wl_list_remove(&L->map.link);
	wl_list_remove(&L->unmap.link);
	wl_list_remove(&L->commit.link);
	wl_list_remove(&L->destroy.link);
	wl_list_remove(&L->new_popup.link);
	wlr_scene_node_destroy(&L->popups->node);
	if (L->server->focused_layer == L) L->server->focused_layer = NULL;
	struct output *o = L->output;
	struct server *s = L->server;
	free(L);
	if (o) arrange_layers(o);
	layer_focus_update(s);
}

static void layer_new_popup(struct wl_listener *l, void *data) {
	struct layer *L = wl_container_of(l, L, new_popup);
	struct wlr_xdg_popup *xp = data;
	if (!xp->base->data) popup_track(xp, L->popups);
}

static void new_layer_surface(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_layer_surface);
	struct wlr_layer_surface_v1 *ls = data;
	if (!ls->output) {
		struct output *o = output_at(s, s->cursor->x, s->cursor->y);
		if (!o) { wlr_layer_surface_v1_destroy(ls); return; }
		ls->output = o->wlr_output;
	}
	struct layer *L = xcalloc(1, sizeof *L);
	L->server = s;
	L->ls = ls;
	ls->data = L;
	struct output *o;
	wl_list_for_each(o, &s->outputs, link) if (o->wlr_output == ls->output) L->output = o;
	L->scene = wlr_scene_layer_surface_v1_create(layer_tree(s, ls->pending.layer), ls);
	L->tag = (struct node_tag){NODE_LAYER, L, 0};
	L->scene->tree->node.data = &L->tag;
	L->popups = wlr_scene_tree_create(s->l_popups);
	wl_list_insert(&s->layers, &L->link);
	L->map.notify = layer_map;
	wl_signal_add(&ls->surface->events.map, &L->map);
	L->unmap.notify = layer_unmap;
	wl_signal_add(&ls->surface->events.unmap, &L->unmap);
	L->commit.notify = layer_commit;
	wl_signal_add(&ls->surface->events.commit, &L->commit);
	L->destroy.notify = layer_destroy;
	wl_signal_add(&ls->events.destroy, &L->destroy);
	L->new_popup.notify = layer_new_popup;
	wl_signal_add(&ls->events.new_popup, &L->new_popup);
}

/* ------------------------------------------------------------ session lock */

static void lock_surface_destroy_noop(struct wl_listener *l, void *data) { (void)l; (void)data; }

static void lock_new_surface(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, lock_new_surface);
	struct wlr_session_lock_surface_v1 *ls = data;
	struct wlr_scene_tree *t = wlr_scene_subsurface_tree_create(s->l_lock, ls->surface);
	struct wlr_box box;
	wlr_output_layout_get_box(s->output_layout, ls->output, &box);
	wlr_scene_node_set_position(&t->node, box.x, box.y);
	wlr_session_lock_surface_v1_configure(ls, box.width, box.height);
	if (!s->lock_focus) {
		s->lock_focus = ls->surface;
		seat_focus_surface(s, ls->surface);
	}
	(void)lock_surface_destroy_noop;
}

static void lock_finish(struct server *s) {
	wl_list_remove(&s->lock_new_surface.link);
	wl_list_remove(&s->lock_unlock.link);
	wl_list_remove(&s->lock_destroy.link);
	s->lock = NULL;
}

static void lock_unlock(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, lock_unlock);
	lock_finish(s);
	s->locked = false;
	s->lock_focus = NULL;
	struct wlr_scene_node *n, *tmp;
	wl_list_for_each_safe(n, tmp, &s->l_lock->children, link) {
		bool keep = false;
		struct output *o;
		wl_list_for_each(o, &s->outputs, link) if (n == &o->lock_bg->node) keep = true;
		if (!keep) wlr_scene_node_destroy(n);
	}
	wlr_scene_node_set_enabled(&s->l_lock->node, false);
	if (s->focused && view_surface(s->focused)) seat_focus_surface(s, view_surface(s->focused));
	else focus_top(s);
}

static void lock_destroy(struct wl_listener *l, void *data) {
	/* the locker died without unlocking: stay locked (black) until a new locker runs */
	struct server *s = wl_container_of(l, s, lock_destroy);
	lock_finish(s);
	s->lock_focus = NULL;
}

static void new_lock(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_lock);
	struct wlr_session_lock_v1 *lock = data;
	if (s->lock) { wlr_session_lock_v1_destroy(lock); return; }
	s->lock = lock;
	s->locked = true;
	s->lock_focus = NULL;
	wlr_seat_keyboard_notify_clear_focus(s->seat);
	wlr_scene_node_set_enabled(&s->l_lock->node, true);
	s->lock_new_surface.notify = lock_new_surface;
	wl_signal_add(&lock->events.new_surface, &s->lock_new_surface);
	s->lock_unlock.notify = lock_unlock;
	wl_signal_add(&lock->events.unlock, &s->lock_unlock);
	s->lock_destroy.notify = lock_destroy;
	wl_signal_add(&lock->events.destroy, &s->lock_destroy);
	wlr_session_lock_v1_send_locked(lock);
}

/* ------------------------------------------------------------ outputs */

static void update_output_config(struct server *s) {
	struct wlr_output_configuration_v1 *cfg = wlr_output_configuration_v1_create();
	struct output *o;
	wl_list_for_each(o, &s->outputs, link) {
		struct wlr_output_configuration_head_v1 *h = wlr_output_configuration_head_v1_create(cfg, o->wlr_output);
		struct wlr_box box;
		wlr_output_layout_get_box(s->output_layout, o->wlr_output, &box);
		h->state.enabled = o->wlr_output->enabled;
		h->state.x = box.x;
		h->state.y = box.y;
	}
	wlr_output_manager_v1_set_configuration(s->output_mgr, cfg);
}

static int output_retry(void *data) {
	struct output *o = data;
	wlr_output_schedule_frame(o->wlr_output);
	return 0;
}

static void output_frame(struct wl_listener *l, void *data) {
	struct output *o = wl_container_of(l, o, frame);
	struct wlr_scene_output *so = wlr_scene_get_scene_output(o->server->scene, o->wlr_output);
	if (!wlr_scene_output_commit(so, NULL)) {
		/* e.g. EBUSY from the kernel (seen with vmwgfx): retry shortly instead of waiting
		 * for new damage, so the screen never stays frozen on the last frame */
		if (!o->retry) o->retry = wl_event_loop_add_timer(o->server->loop, output_retry, o);
		if (o->retry) wl_event_source_timer_update(o->retry, 8);
	}
	struct timespec now;
	clock_gettime(CLOCK_MONOTONIC, &now);
	wlr_scene_output_send_frame_done(so, &now);
}

static void output_request_state(struct wl_listener *l, void *data) {
	struct output *o = wl_container_of(l, o, request_state);
	const struct wlr_output_event_request_state *e = data;
	wlr_output_commit_state(o->wlr_output, e->state);
	arrange_layers(o);
}

static void output_destroy(struct wl_listener *l, void *data) {
	struct output *o = wl_container_of(l, o, destroy);
	struct server *s = o->server;
	wl_list_remove(&o->frame.link);
	wl_list_remove(&o->request_state.link);
	wl_list_remove(&o->destroy.link);
	wl_list_remove(&o->link);
	if (o->retry) wl_event_source_remove(o->retry);
	struct layer *L;
	wl_list_for_each(L, &s->layers, link) if (L->output == o) L->output = NULL;
	if (o->lock_bg) wlr_scene_node_destroy(&o->lock_bg->node);
	free(o);
	update_output_config(s);
}

static void new_output(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_output);
	struct wlr_output *wo = data;
	wlr_output_init_render(wo, s->allocator, s->renderer);
	struct wlr_output_state st;
	wlr_output_state_init(&st);
	wlr_output_state_set_enabled(&st, true);
	struct wlr_output_mode *mode = wlr_output_preferred_mode(wo);
	if (mode) wlr_output_state_set_mode(&st, mode);
	wlr_output_commit_state(wo, &st);
	wlr_output_state_finish(&st);

	struct output *o = xcalloc(1, sizeof *o);
	o->wlr_output = wo;
	o->server = s;
	o->frame.notify = output_frame;
	wl_signal_add(&wo->events.frame, &o->frame);
	o->request_state.notify = output_request_state;
	wl_signal_add(&wo->events.request_state, &o->request_state);
	o->destroy.notify = output_destroy;
	wl_signal_add(&wo->events.destroy, &o->destroy);
	static const float black[4] = {0.04f, 0.03f, 0.03f, 1};
	o->lock_bg = wlr_scene_rect_create(s->l_lock, 1, 1, black);
	wlr_scene_node_lower_to_bottom(&o->lock_bg->node);
	o->scene_output = wlr_scene_output_create(s->scene, wo);
	wl_list_insert(&s->outputs, &o->link);

	struct wlr_output_layout_output *lo = wlr_output_layout_add_auto(s->output_layout, wo);
	wlr_scene_output_layout_add_output(s->scene_layout, lo, o->scene_output);
	struct wlr_box b;
	wlr_output_layout_get_box(s->output_layout, wo, &b);
	wlr_scene_rect_set_size(o->lock_bg, b.width, b.height);
	wlr_scene_node_set_position(&o->lock_bg->node, b.x, b.y);
	arrange_layers(o);
	update_output_config(s);
}

static void output_layout_change(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, output_layout_change);
	struct output *o;
	wl_list_for_each(o, &s->outputs, link) {
		arrange_layers(o);
		struct wlr_box b;
		wlr_output_layout_get_box(s->output_layout, o->wlr_output, &b);
		wlr_scene_rect_set_size(o->lock_bg, b.width, b.height);
		wlr_scene_node_set_position(&o->lock_bg->node, b.x, b.y);
	}
	update_output_config(s);
}

static void output_manager_apply(struct server *s, struct wlr_output_configuration_v1 *cfg, bool test) {
	bool ok = true;
	struct wlr_output_configuration_head_v1 *h;
	wl_list_for_each(h, &cfg->heads, link) {
		struct wlr_output_state st;
		wlr_output_state_init(&st);
		wlr_output_head_v1_state_apply(&h->state, &st);
		if (test) ok &= wlr_output_test_state(h->state.output, &st);
		else {
			ok &= wlr_output_commit_state(h->state.output, &st);
			if (h->state.enabled) wlr_output_layout_add(s->output_layout, h->state.output, h->state.x, h->state.y);
			else wlr_output_layout_remove(s->output_layout, h->state.output);
		}
		wlr_output_state_finish(&st);
	}
	if (ok) wlr_output_configuration_v1_send_succeeded(cfg);
	else wlr_output_configuration_v1_send_failed(cfg);
	wlr_output_configuration_v1_destroy(cfg);
	if (!test) update_output_config(s);
}

static void output_apply(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, output_apply);
	output_manager_apply(s, data, false);
}

static void output_test(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, output_test);
	output_manager_apply(s, data, true);
}

static void set_outputs_power(struct server *s, bool on) {
	struct output *o;
	wl_list_for_each(o, &s->outputs, link) {
		struct wlr_output_state st;
		wlr_output_state_init(&st);
		wlr_output_state_set_enabled(&st, on);
		wlr_output_commit_state(o->wlr_output, &st);
		wlr_output_state_finish(&st);
	}
}

static void power_set_mode(struct wl_listener *l, void *data) {
	struct wlr_output_power_v1_set_mode_event *e = data;
	struct wlr_output_state st;
	wlr_output_state_init(&st);
	wlr_output_state_set_enabled(&st, e->mode == ZWLR_OUTPUT_POWER_V1_MODE_ON);
	wlr_output_commit_state(e->output, &st);
	wlr_output_state_finish(&st);
}

/* ------------------------------------------------------------ hit testing */

static struct node_tag *tag_at(struct server *s, double lx, double ly, struct wlr_surface **surface,
		double *sx, double *sy) {
	*surface = NULL;
	struct wlr_scene_node *node = wlr_scene_node_at(&s->scene->tree.node, lx, ly, sx, sy);
	if (!node) return NULL;
	if (node->type == WLR_SCENE_NODE_BUFFER) {
		struct wlr_scene_buffer *sb = wlr_scene_buffer_from_node(node);
		struct wlr_scene_surface *ss = wlr_scene_surface_try_from_buffer(sb);
		if (ss) *surface = ss->surface;
	}
	for (struct wlr_scene_node *n = node; n; n = n->parent ? &n->parent->node : NULL) {
		if (n->data) return n->data;
	}
	return NULL;
}

static int title_button_at(struct view *v, double lx, double ly) {
	struct server *s = v->server;
	int fx = v->x - deco_side(v), fy = v->y - deco_top(v);
	double rx = lx - fx, ry = ly - fy;
	int w = v->w + 2 * s->cfg.border;
	if (ry < 0 || ry > s->cfg.title_h) return 0;
	for (int i = 0; i < 3; i++) {
		double cx = w - s->cfg.border - 16 - i * 22;
		if (rx >= cx - 10 && rx <= cx + 10) return i + 1;
	}
	return 0;
}

/* ------------------------------------------------------------ cursor */

static void set_hover(struct server *s, struct view *hv, int btn) {
	struct view *v;
	wl_list_for_each(v, &s->views, link) {
		int want = (v == hv) ? btn : 0;
		if (v->hover_button != want) { v->hover_button = want; if (v->mapped && v->ssd) view_draw_title(v); }
	}
}

static void process_motion(struct server *s, uint32_t time) {
	if (s->cursor_mode == CUR_MOVE) {
		struct view *v = s->grabbed;
		v->x = s->cursor->x - s->grab_x;
		v->y = s->cursor->y - s->grab_y;
		view_place_tree(v);
		if (v->type == VIEW_X11) wlr_xwayland_surface_configure(v->xsurface, v->x, v->y, v->w, v->h);
		return;
	}
	if (s->cursor_mode == CUR_RESIZE) {
		struct view *v = s->grabbed;
		double dx = s->cursor->x - s->grab_x, dy = s->cursor->y - s->grab_y;
		struct wlr_box b = s->grab_box;
		int x = b.x, y = b.y, w = b.width, h = b.height;
		if (s->resize_edges & WLR_EDGE_LEFT) { x = b.x + dx; w = b.width - dx; }
		else if (s->resize_edges & WLR_EDGE_RIGHT) w = b.width + dx;
		if (s->resize_edges & WLR_EDGE_TOP) { y = b.y + dy; h = b.height - dy; }
		else if (s->resize_edges & WLR_EDGE_BOTTOM) h = b.height + dy;
		if (w < 120) { if (s->resize_edges & WLR_EDGE_LEFT) x -= 120 - w; w = 120; }
		if (h < 60) { if (s->resize_edges & WLR_EDGE_TOP) y -= 60 - h; h = 60; }
		if (v->type == VIEW_XDG) {
			/* position follows on commit for left/top edges */
			if (!(s->resize_edges & WLR_EDGE_LEFT)) v->x = x;
			if (!(s->resize_edges & WLR_EDGE_TOP)) v->y = y;
			wlr_xdg_toplevel_set_size(v->xdg, w, h);
		} else {
			view_set_content(v, x, y, w, h);
		}
		return;
	}
	double sx, sy;
	struct wlr_surface *surface;
	struct node_tag *tag = tag_at(s, s->cursor->x, s->cursor->y, &surface, &sx, &sy);
	struct view *hv = NULL;
	int hbtn = 0;
	if (tag && tag->kind == NODE_TITLE) { hv = tag->ptr; hbtn = title_button_at(hv, s->cursor->x, s->cursor->y); }
	set_hover(s, hv, hbtn);
	if (!surface) {
		const char *name = "default";
		if (tag && tag->kind == NODE_BORDER) {
			uint32_t e = tag->edges;
			struct view *v = tag->ptr;
			if (e == WLR_EDGE_BOTTOM || e == WLR_EDGE_LEFT || e == WLR_EDGE_RIGHT) {
				/* corners */
				if (s->cursor->y > v->y + v->h - 16) e |= WLR_EDGE_BOTTOM;
				if (s->cursor->x < v->x + 16) e |= WLR_EDGE_LEFT;
				if (s->cursor->x > v->x + v->w - 16) e |= WLR_EDGE_RIGHT;
			}
			name = wlr_xcursor_get_resize_name(e);
		}
		wlr_cursor_set_xcursor(s->cursor, s->cursor_mgr, name);
		wlr_seat_pointer_clear_focus(s->seat);
		return;
	}
	if (s->cfg.focus_follows_mouse && tag && tag->kind == NODE_VIEW && tag->ptr != s->focused)
		focus_view(tag->ptr, false);
	wlr_seat_pointer_notify_enter(s->seat, surface, sx, sy);
	wlr_seat_pointer_notify_motion(s->seat, time, sx, sy);
}

static void cursor_motion(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, cursor_motion);
	struct wlr_pointer_motion_event *e = data;
	wlr_idle_notifier_v1_notify_activity(s->idle_notifier, s->seat);
	wlr_relative_pointer_manager_v1_send_relative_motion(s->relative_pointer, s->seat,
		(uint64_t)e->time_msec * 1000, e->delta_x, e->delta_y, e->unaccel_dx, e->unaccel_dy);
	if (s->active_constraint && s->active_constraint->type == WLR_POINTER_CONSTRAINT_V1_LOCKED &&
			s->cursor_mode == CUR_PASSTHROUGH)
		return;
	wlr_cursor_move(s->cursor, &e->pointer->base, e->delta_x, e->delta_y);
	process_motion(s, e->time_msec);
}

static void cursor_motion_abs(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, cursor_motion_abs);
	struct wlr_pointer_motion_absolute_event *e = data;
	wlr_idle_notifier_v1_notify_activity(s->idle_notifier, s->seat);
	wlr_cursor_warp_absolute(s->cursor, &e->pointer->base, e->x, e->y);
	process_motion(s, e->time_msec);
}

static bool super_held(struct server *s) {
	struct wlr_keyboard *kb = wlr_seat_get_keyboard(s->seat);
	return kb && (wlr_keyboard_get_modifiers(kb) & WLR_MODIFIER_LOGO);
}

static void cursor_button(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, cursor_button);
	struct wlr_pointer_button_event *e = data;
	wlr_idle_notifier_v1_notify_activity(s->idle_notifier, s->seat);
	s->super_tap = false;
	if (e->state == WL_POINTER_BUTTON_STATE_RELEASED) {
		if (s->cursor_mode == CUR_BUTTON) {
			double sx, sy;
			struct wlr_surface *surf;
			struct node_tag *tag = tag_at(s, s->cursor->x, s->cursor->y, &surf, &sx, &sy);
			struct view *v = s->grabbed;
			if (tag && tag->kind == NODE_TITLE && tag->ptr == v &&
					title_button_at(v, s->cursor->x, s->cursor->y) == s->pressed_button) {
				if (s->pressed_button == 1) view_close(v);
				else if (s->pressed_button == 2) view_set_maximized(v, !v->maximized);
				else if (s->pressed_button == 3) view_minimize(v);
			}
			s->cursor_mode = CUR_PASSTHROUGH;
			s->grabbed = NULL;
			return;
		}
		if (s->cursor_mode != CUR_PASSTHROUGH) {
			struct view *v = s->grabbed;
			/* drop at the top edge to maximise, at the sides to snap */
			if (s->cursor_mode == CUR_MOVE && v) {
				struct output *o = output_at(s, s->cursor->x, s->cursor->y);
				if (o) {
					if (s->cursor->y <= o->full.y + 2) view_snap(v, 2);
					else if (s->cursor->x <= o->full.x + 2) view_snap(v, 0);
					else if (s->cursor->x >= o->full.x + o->full.width - 3) view_snap(v, 1);
				}
			}
			s->cursor_mode = CUR_PASSTHROUGH;
			s->grabbed = NULL;
			return;
		}
		wlr_seat_pointer_notify_button(s->seat, e->time_msec, e->button, e->state);
		return;
	}
	if (s->locked) {
		wlr_seat_pointer_notify_button(s->seat, e->time_msec, e->button, e->state);
		return;
	}
	double sx, sy;
	struct wlr_surface *surface;
	struct node_tag *tag = tag_at(s, s->cursor->x, s->cursor->y, &surface, &sx, &sy);
	struct view *v = NULL;
	if (tag && (tag->kind == NODE_VIEW || tag->kind == NODE_TITLE || tag->kind == NODE_BORDER)) v = tag->ptr;
	if (v) {
		focus_view(v, true);
		/* SUPER + left drag moves, SUPER + right drag resizes */
		if (super_held(s)) {
			if (e->button == 0x110) { begin_interactive(v, CUR_MOVE, 0); return; }
			if (e->button == 0x111) {
				uint32_t edges = (s->cursor->x < v->x + v->w / 2 ? WLR_EDGE_LEFT : WLR_EDGE_RIGHT) |
					(s->cursor->y < v->y + v->h / 2 ? WLR_EDGE_TOP : WLR_EDGE_BOTTOM);
				begin_interactive(v, CUR_RESIZE, edges);
				return;
			}
		}
		if (tag->kind == NODE_TITLE && e->button == 0x110) {
			int b = title_button_at(v, s->cursor->x, s->cursor->y);
			if (b) { s->cursor_mode = CUR_BUTTON; s->grabbed = v; s->pressed_button = b; return; }
			static uint32_t last_click;
			static struct view *last_view;
			if (last_view == v && e->time_msec - last_click < 400) {
				view_set_maximized(v, !v->maximized);
				last_click = 0;
				return;
			}
			last_click = e->time_msec;
			last_view = v;
			begin_interactive(v, CUR_MOVE, 0);
			return;
		}
		if (tag->kind == NODE_TITLE && e->button == 0x112) { view_close(v); return; }   /* middle click */
		if (tag->kind == NODE_BORDER && e->button == 0x110) {
			uint32_t edges = tag->edges;
			if (s->cursor->y > v->y + v->h - 16) edges |= WLR_EDGE_BOTTOM;
			if (s->cursor->x < v->x + 16) edges |= WLR_EDGE_LEFT;
			if (s->cursor->x > v->x + v->w - 16) edges |= WLR_EDGE_RIGHT;
			begin_interactive(v, CUR_RESIZE, edges);
			return;
		}
	} else if (tag && tag->kind == NODE_LAYER) {
		struct layer *L = tag->ptr;
		if (L->ls->current.keyboard_interactive != ZWLR_LAYER_SURFACE_V1_KEYBOARD_INTERACTIVITY_NONE) {
			s->focused_layer = L;
			seat_focus_surface(s, L->ls->surface);
		}
	} else if (tag && tag->kind == NODE_UNMANAGED) {
		struct unmanaged *u = tag->ptr;
		if (wlr_xwayland_surface_override_redirect_wants_focus(u->xsurface))
			seat_focus_surface(s, u->xsurface->surface);
	}
	wlr_seat_pointer_notify_button(s->seat, e->time_msec, e->button, e->state);
}

static void cursor_axis(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, cursor_axis);
	struct wlr_pointer_axis_event *e = data;
	wlr_idle_notifier_v1_notify_activity(s->idle_notifier, s->seat);
	wlr_seat_pointer_notify_axis(s->seat, e->time_msec, e->orientation, e->delta,
		e->delta_discrete, e->source, e->relative_direction);
}

static void cursor_frame(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, cursor_frame);
	wlr_seat_pointer_notify_frame(s->seat);
}

static void request_cursor(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, request_cursor);
	struct wlr_seat_pointer_request_set_cursor_event *e = data;
	if (s->seat->pointer_state.focused_client == e->seat_client && s->cursor_mode == CUR_PASSTHROUGH)
		wlr_cursor_set_surface(s->cursor, e->surface, e->hotspot_x, e->hotspot_y);
}

static void cursor_shape(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, cursor_shape);
	struct wlr_cursor_shape_manager_v1_request_set_shape_event *e = data;
	if (s->seat->pointer_state.focused_client == e->seat_client && s->cursor_mode == CUR_PASSTHROUGH)
		wlr_cursor_set_xcursor(s->cursor, s->cursor_mgr, wlr_cursor_shape_v1_name(e->shape));
}

static void pointer_focus_change(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, pointer_focus_change);
	struct wlr_seat_pointer_focus_change_event *e = data;
	if (!e->new_surface) wlr_cursor_set_xcursor(s->cursor, s->cursor_mgr, "default");
	/* pointer constraints follow pointer focus */
	struct wlr_pointer_constraint_v1 *c = e->new_surface ?
		wlr_pointer_constraints_v1_constraint_for_surface(s->constraints, e->new_surface, s->seat) : NULL;
	if (c != s->active_constraint) {
		if (s->active_constraint) wlr_pointer_constraint_v1_send_deactivated(s->active_constraint);
		s->active_constraint = c;
		if (c) wlr_pointer_constraint_v1_send_activated(c);
	}
}

struct constraint_ctx { struct server *s; struct wlr_pointer_constraint_v1 *c; struct wl_listener destroy; };

static void constraint_destroy(struct wl_listener *l, void *data) {
	struct constraint_ctx *ctx = wl_container_of(l, ctx, destroy);
	if (ctx->s->active_constraint == ctx->c) ctx->s->active_constraint = NULL;
	wl_list_remove(&ctx->destroy.link);
	free(ctx);
}

static void new_constraint(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_constraint);
	struct wlr_pointer_constraint_v1 *c = data;
	struct constraint_ctx *ctx = xcalloc(1, sizeof *ctx);
	ctx->s = s; ctx->c = c;
	ctx->destroy.notify = constraint_destroy;
	wl_signal_add(&c->events.destroy, &ctx->destroy);
	if (s->seat->pointer_state.focused_surface == c->surface) {
		if (s->active_constraint && s->active_constraint != c)
			wlr_pointer_constraint_v1_send_deactivated(s->active_constraint);
		s->active_constraint = c;
		wlr_pointer_constraint_v1_send_activated(c);
	}
}

/* ------------------------------------------------------------ seat misc */

static void request_set_selection(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, request_set_selection);
	struct wlr_seat_request_set_selection_event *e = data;
	wlr_seat_set_selection(s->seat, e->source, e->serial);
}

static void request_set_primary(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, request_set_primary);
	struct wlr_seat_request_set_primary_selection_event *e = data;
	wlr_seat_set_primary_selection(s->seat, e->source, e->serial);
}

static void request_start_drag(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, request_start_drag);
	struct wlr_seat_request_start_drag_event *e = data;
	if (wlr_seat_validate_pointer_grab_serial(s->seat, e->origin, e->serial))
		wlr_seat_start_pointer_drag(s->seat, e->drag, e->serial);
	else
		wlr_data_source_destroy(e->drag->source);
}

struct drag_icon { struct server *s; struct wlr_scene_tree *tree; struct wl_listener destroy, motion; };

static void drag_icon_destroy(struct wl_listener *l, void *data) {
	struct drag_icon *d = wl_container_of(l, d, destroy);
	wl_list_remove(&d->destroy.link);
	wl_list_remove(&d->motion.link);
	free(d);
}

static void drag_icon_motion(struct wl_listener *l, void *data) {
	struct drag_icon *d = wl_container_of(l, d, motion);
	wlr_scene_node_set_position(&d->tree->node, d->s->cursor->x, d->s->cursor->y);
}

static void start_drag(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, start_drag);
	struct wlr_drag *drag = data;
	if (!drag->icon) return;
	struct drag_icon *d = xcalloc(1, sizeof *d);
	d->s = s;
	d->tree = wlr_scene_drag_icon_create(s->l_drag, drag->icon);
	wlr_scene_node_set_position(&d->tree->node, s->cursor->x, s->cursor->y);
	d->destroy.notify = drag_icon_destroy;
	wl_signal_add(&drag->icon->events.destroy, &d->destroy);
	d->motion.notify = drag_icon_motion;
	wl_signal_add(&s->cursor->events.motion, &d->motion);
}

/* idle inhibitors (video players, games) */
struct inhibitor { struct server *s; struct wl_listener destroy; };
static int n_inhibitors;

static void inhibitor_destroy(struct wl_listener *l, void *data) {
	struct inhibitor *i = wl_container_of(l, i, destroy);
	n_inhibitors--;
	wlr_idle_notifier_v1_set_inhibited(i->s->idle_notifier, n_inhibitors > 0);
	wl_list_remove(&i->destroy.link);
	free(i);
}

static void new_inhibitor(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_inhibitor);
	struct wlr_idle_inhibitor_v1 *in = data;
	struct inhibitor *i = xcalloc(1, sizeof *i);
	i->s = s;
	i->destroy.notify = inhibitor_destroy;
	wl_signal_add(&in->events.destroy, &i->destroy);
	n_inhibitors++;
	wlr_idle_notifier_v1_set_inhibited(s->idle_notifier, true);
}

static void request_activate(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, request_activate);
	struct wlr_xdg_activation_v1_request_activate_event *e = data;
	struct wlr_xdg_toplevel *t = wlr_xdg_toplevel_try_from_wlr_surface(e->surface);
	if (!t) return;
	struct view *v = view_for_xdg(s, t);
	if (v && v->mapped) focus_view(v, true);
}

/* ------------------------------------------------------------ actions */

static void cycle(struct server *s, bool back) {
	struct view *v, *first = NULL, *last = NULL;
	int n = 0;
	wl_list_for_each(v, &s->views, link) {
		if (!v->mapped || v->ws != s->ws) continue;
		if (!first) first = v;
		last = v;
		n++;
	}
	if (n < 2 && !(n == 1 && first->minimized)) return;
	if (!back) {
		/* bring the least recently used window to front */
		focus_view(last, true);
	} else {
		/* send the current one to the back */
		struct view *cur = s->focused;
		if (!cur) return;
		struct view *next = NULL;
		wl_list_for_each(v, &s->views, link) {
			if (v != cur && v->mapped && v->ws == s->ws && !v->minimized) { next = v; break; }
		}
		if (!next) return;
		wl_list_remove(&cur->link);
		wl_list_insert(s->views.prev, &cur->link);
		wlr_scene_node_lower_to_bottom(&cur->tree->node);
		focus_view(next, true);
	}
}

static bool load_config(struct server *s);
static void apply_keyboard_config(struct server *s);

static void run_action(struct server *s, enum action a, int arg, const char *cmd) {
	struct view *v = s->focused;
	switch (a) {
	case A_EXEC: if (cmd) spawn(cmd); break;
	case A_CLOSE: if (v) view_close(v); break;
	case A_KILL: if (v) { pid_t pid = 0;
		if (v->type == VIEW_XDG) wl_client_get_credentials(v->xdg->base->client->client, &pid, NULL, NULL);
		else pid = v->xsurface->pid;
		if (pid > 1) kill(pid, SIGKILL); } break;
	case A_MAXIMIZE: if (v) view_set_maximized(v, !v->maximized); break;
	case A_FULLSCREEN: if (v) view_set_fullscreen(v, !v->fullscreen); break;
	case A_MINIMIZE: if (v) view_minimize(v); break;
	case A_TILING:
		s->ws_tiling[s->ws] = !s->ws_tiling[s->ws];
		if (!s->ws_tiling[s->ws]) {
			struct view *w;
			wl_list_for_each(w, &s->views, link) {
				if (w->ws == s->ws && w->mapped && !w->maximized && !w->fullscreen) view_restore(w);
				if (w->ws == s->ws) w->floating_override = false;
			}
		}
		arrange_workspace(s, s->ws);
		ipc_changed(s);
		break;
	case A_FLOAT: if (v) { v->floating_override = !v->floating_override;
		if (v->floating_override) { view_restore(v); view_center(v); }
		arrange_workspace(s, s->ws); } break;
	case A_WORKSPACE: switch_workspace(s, arg); break;
	case A_MOVE_TO: if (v) view_move_to_ws(v, arg); break;
	case A_WS_NEXT: switch_workspace(s, s->ws % NWS + 1); break;
	case A_WS_PREV: switch_workspace(s, (s->ws + NWS - 2) % NWS + 1); break;
	case A_CYCLE: cycle(s, false); break;
	case A_CYCLE_BACK: cycle(s, true); break;
	case A_SNAP_LEFT: if (v) view_snap(v, 0); break;
	case A_SNAP_RIGHT: if (v) view_snap(v, 1); break;
	case A_SNAP_UP: if (v) view_snap(v, 2); break;
	case A_SNAP_DOWN: if (v) { if (v->maximized) view_set_maximized(v, false); else view_snap(v, 3); } break;
	case A_CENTER: if (v && !v->maximized && !v->fullscreen) view_center(v); break;
	case A_EXIT: wl_display_terminate(s->display); break;
	case A_RELOAD: load_config(s); apply_keyboard_config(s); arrange_all(s); break;
	default: break;
	}
}

static enum action parse_action(const char *name) {
	static const struct { const char *n; enum action a; } map[] = {
		{"exec", A_EXEC}, {"close", A_CLOSE}, {"kill", A_KILL}, {"maximize", A_MAXIMIZE},
		{"fullscreen", A_FULLSCREEN}, {"minimize", A_MINIMIZE}, {"toggle-tiling", A_TILING},
		{"toggle-floating", A_FLOAT}, {"workspace", A_WORKSPACE}, {"move-to", A_MOVE_TO},
		{"workspace-next", A_WS_NEXT}, {"workspace-prev", A_WS_PREV}, {"cycle", A_CYCLE},
		{"cycle-back", A_CYCLE_BACK}, {"snap-left", A_SNAP_LEFT}, {"snap-right", A_SNAP_RIGHT},
		{"snap-up", A_SNAP_UP}, {"snap-down", A_SNAP_DOWN}, {"center", A_CENTER}, {"exit", A_EXIT},
		{"reload", A_RELOAD},
	};
	for (size_t i = 0; i < sizeof map / sizeof *map; i++)
		if (strcmp(map[i].n, name) == 0) return map[i].a;
	return A_NONE;
}

/* ------------------------------------------------------------ keyboard */

static bool handle_binding(struct server *s, uint32_t mods, xkb_keysym_t sym) {
	for (int i = 0; i < s->cfg.nbinds; i++) {
		struct bind *b = &s->cfg.binds[i];
		if (b->super_tap) continue;
		if (b->mods == mods && b->sym == sym) {
			run_action(s, b->action, b->arg, b->cmd);
			return true;
		}
	}
	return false;
}

static void keyboard_modifiers(struct wl_listener *l, void *data) {
	struct keyboard *k = wl_container_of(l, k, modifiers);
	wlr_seat_set_keyboard(k->server->seat, k->wlr_keyboard);
	wlr_seat_keyboard_notify_modifiers(k->server->seat, &k->wlr_keyboard->modifiers);
}

static void keyboard_key(struct wl_listener *l, void *data) {
	struct keyboard *k = wl_container_of(l, k, key);
	struct server *s = k->server;
	struct wlr_keyboard_key_event *e = data;
	wlr_idle_notifier_v1_notify_activity(s->idle_notifier, s->seat);
	uint32_t keycode = e->keycode + 8;
	const xkb_keysym_t *syms;
	/* level-0 keysyms so SUPER+SHIFT+1 matches "1", not "exclam" */
	xkb_layout_index_t layout = xkb_state_key_get_layout(k->wlr_keyboard->xkb_state, keycode);
	int n = xkb_keymap_key_get_syms_by_level(k->wlr_keyboard->keymap, keycode, layout, 0, &syms);
	uint32_t mods = wlr_keyboard_get_modifiers(k->wlr_keyboard) &
		(WLR_MODIFIER_SHIFT | WLR_MODIFIER_CTRL | WLR_MODIFIER_ALT | WLR_MODIFIER_LOGO);
	bool handled = false;
	bool pressed = e->state == WL_KEYBOARD_KEY_STATE_PRESSED;

	if (pressed) {
		/* VT switching: CTRL+ALT+F1..F12 */
		const xkb_keysym_t *rs;
		int rn = xkb_state_key_get_syms(k->wlr_keyboard->xkb_state, keycode, &rs);
		for (int i = 0; i < rn; i++) {
			if (rs[i] >= XKB_KEY_XF86Switch_VT_1 && rs[i] <= XKB_KEY_XF86Switch_VT_12) {
				if (s->session) wlr_session_change_vt(s->session, rs[i] - XKB_KEY_XF86Switch_VT_1 + 1);
				return;
			}
		}
		bool is_super = n > 0 && (syms[0] == XKB_KEY_Super_L || syms[0] == XKB_KEY_Super_R);
		s->super_tap = is_super && mods == 0;
		if (!is_super) s->super_tap = false;
		if (!s->locked) {
			for (int i = 0; i < n && !handled; i++) handled = handle_binding(s, mods, syms[i]);
			/* also try the shifted keysym, for binds like XF86 keys or punctuation */
			if (!handled) {
				int rn2 = xkb_state_key_get_syms(k->wlr_keyboard->xkb_state, keycode, &rs);
				for (int i = 0; i < rn2 && !handled; i++) handled = handle_binding(s, mods, rs[i]);
			}
		} else {
			/* while locked only media/brightness keys */
			int rn2 = xkb_state_key_get_syms(k->wlr_keyboard->xkb_state, keycode, &rs);
			for (int i = 0; i < rn2 && !handled; i++)
				if (rs[i] >= 0x1008FF00 && rs[i] <= 0x1008FFFF) handled = handle_binding(s, mods, rs[i]);
		}
		if (handled) s->super_tap = false;
	} else if (s->super_tap && n > 0 && (syms[0] == XKB_KEY_Super_L || syms[0] == XKB_KEY_Super_R)) {
		s->super_tap = false;
		if (!s->locked) {
			for (int i = 0; i < s->cfg.nbinds; i++) {
				struct bind *b = &s->cfg.binds[i];
				if (b->super_tap) { run_action(s, b->action, b->arg, b->cmd); break; }
			}
		}
	}
	if (!handled) {
		wlr_seat_set_keyboard(s->seat, k->wlr_keyboard);
		wlr_seat_keyboard_notify_key(s->seat, e->time_msec, e->keycode, e->state);
	}
}

static void keyboard_destroy(struct wl_listener *l, void *data) {
	struct keyboard *k = wl_container_of(l, k, destroy);
	wl_list_remove(&k->modifiers.link);
	wl_list_remove(&k->key.link);
	wl_list_remove(&k->destroy.link);
	wl_list_remove(&k->link);
	free(k);
}

static void keyboard_apply(struct server *s, struct wlr_keyboard *kb) {
	struct xkb_rule_names rules = {
		.layout = s->cfg.kb_layout, .variant = s->cfg.kb_variant,
		.options = s->cfg.kb_options, .model = s->cfg.kb_model,
	};
	struct xkb_context *ctx = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
	struct xkb_keymap *km = xkb_keymap_new_from_names(ctx, &rules, XKB_KEYMAP_COMPILE_NO_FLAGS);
	if (!km) {
		wlr_log(WLR_ERROR, "bad keyboard layout '%s', falling back to us", s->cfg.kb_layout ? s->cfg.kb_layout : "");
		km = xkb_keymap_new_from_names(ctx, NULL, XKB_KEYMAP_COMPILE_NO_FLAGS);
	}
	wlr_keyboard_set_keymap(kb, km);
	xkb_keymap_unref(km);
	xkb_context_unref(ctx);
	wlr_keyboard_set_repeat_info(kb, s->cfg.repeat_rate, s->cfg.repeat_delay);
}

static void apply_keyboard_config(struct server *s) {
	struct keyboard *k;
	wl_list_for_each(k, &s->keyboards, link) keyboard_apply(s, k->wlr_keyboard);
}

static void new_keyboard(struct server *s, struct wlr_input_device *dev) {
	struct wlr_keyboard *kb = wlr_keyboard_from_input_device(dev);
	struct keyboard *k = xcalloc(1, sizeof *k);
	k->server = s;
	k->wlr_keyboard = kb;
	keyboard_apply(s, kb);
	k->modifiers.notify = keyboard_modifiers;
	wl_signal_add(&kb->events.modifiers, &k->modifiers);
	k->key.notify = keyboard_key;
	wl_signal_add(&kb->events.key, &k->key);
	k->destroy.notify = keyboard_destroy;
	wl_signal_add(&dev->events.destroy, &k->destroy);
	wlr_seat_set_keyboard(s->seat, kb);
	wl_list_insert(&s->keyboards, &k->link);
}

static void new_pointer(struct server *s, struct wlr_input_device *dev) {
	if (wlr_input_device_is_libinput(dev)) {
		struct libinput_device *li = wlr_libinput_get_device_handle(dev);
		if (libinput_device_config_tap_get_finger_count(li) > 0) {
			libinput_device_config_tap_set_enabled(li, s->cfg.tap ? LIBINPUT_CONFIG_TAP_ENABLED : LIBINPUT_CONFIG_TAP_DISABLED);
			if (libinput_device_config_scroll_has_natural_scroll(li))
				libinput_device_config_scroll_set_natural_scroll_enabled(li, s->cfg.natural_scroll);
			libinput_device_config_dwt_set_enabled(li, LIBINPUT_CONFIG_DWT_ENABLED);
		}
	}
	wlr_cursor_attach_input_device(s->cursor, dev);
}

static void new_input(struct wl_listener *l, void *data) {
	struct server *s = wl_container_of(l, s, new_input);
	struct wlr_input_device *dev = data;
	if (dev->type == WLR_INPUT_DEVICE_KEYBOARD) new_keyboard(s, dev);
	else if (dev->type == WLR_INPUT_DEVICE_POINTER || dev->type == WLR_INPUT_DEVICE_TOUCH ||
			dev->type == WLR_INPUT_DEVICE_TABLET) new_pointer(s, dev);
	uint32_t caps = WL_SEAT_CAPABILITY_POINTER;
	if (!wl_list_empty(&s->keyboards)) caps |= WL_SEAT_CAPABILITY_KEYBOARD;
	wlr_seat_set_capabilities(s->seat, caps);
}

/* ------------------------------------------------------------ config */

static char *trim(char *p) {
	while (isspace((unsigned char)*p)) p++;
	char *e = p + strlen(p);
	while (e > p && isspace((unsigned char)e[-1])) *--e = 0;
	return p;
}

static void free_config(struct config *c) {
	for (int i = 0; i < c->nbinds; i++) free(c->binds[i].cmd);
	for (int i = 0; i < c->nautostart; i++) free(c->autostart[i]);
	free(c->font); free(c->kb_layout); free(c->kb_variant); free(c->kb_options); free(c->kb_model);
	free(c->path);
	memset(c, 0, sizeof *c);
}

static void default_config(struct config *c) {
	c->border = 2; c->title_h = 30; c->gap = 8;
	parse_color("#ff6a00", c->active);
	parse_color("#3a2a24", c->inactive);
	parse_color("#1a110e", c->title_bg);
	parse_color("#f0e6e0", c->title_fg);
	parse_color("#ed4034", c->urgent);
	c->font = strdup("Inter Semi-Bold 10");
	c->repeat_rate = 30; c->repeat_delay = 400;
	c->tap = true; c->natural_scroll = false; c->focus_follows_mouse = false;
}

/* Calamares writes the chosen keyboard layout here; use it unless the config overrides it. */
static void read_system_keyboard(struct config *c) {
	FILE *f = fopen("/etc/X11/xorg.conf.d/00-keyboard.conf", "r");
	if (!f) return;
	char line[512];
	while (fgets(line, sizeof line, f)) {
		char key[64], val[256];
		if (sscanf(line, " Option \"%63[^\"]\" \"%255[^\"]\"", key, val) != 2) continue;
		char **dst = !strcmp(key, "XkbLayout") ? &c->kb_layout : !strcmp(key, "XkbVariant") ? &c->kb_variant :
			!strcmp(key, "XkbOptions") ? &c->kb_options : !strcmp(key, "XkbModel") ? &c->kb_model : NULL;
		if (dst) { free(*dst); *dst = strdup(val); }
	}
	fclose(f);
}

static bool parse_bind(struct config *c, char *spec, char *rest, int lineno) {
	if (c->nbinds >= MAX_BINDS) return false;
	struct bind b = {0};
	if (!strcmp(spec, "SUPER_TAP")) {
		b.super_tap = true;
	} else {
		char *save = NULL;
		char *key = NULL;
		for (char *tok = strtok_r(spec, "+", &save); tok; tok = strtok_r(NULL, "+", &save)) {
			if (!strcasecmp(tok, "SUPER") || !strcasecmp(tok, "LOGO") || !strcasecmp(tok, "MOD4")) b.mods |= WLR_MODIFIER_LOGO;
			else if (!strcasecmp(tok, "ALT") || !strcasecmp(tok, "MOD1")) b.mods |= WLR_MODIFIER_ALT;
			else if (!strcasecmp(tok, "CTRL") || !strcasecmp(tok, "CONTROL")) b.mods |= WLR_MODIFIER_CTRL;
			else if (!strcasecmp(tok, "SHIFT")) b.mods |= WLR_MODIFIER_SHIFT;
			else key = tok;
		}
		if (!key) { wlr_log(WLR_ERROR, "config:%d: bind without a key", lineno); return false; }
		b.sym = xkb_keysym_from_name(key, XKB_KEYSYM_NO_FLAGS);
		if (b.sym == XKB_KEY_NoSymbol) b.sym = xkb_keysym_from_name(key, XKB_KEYSYM_CASE_INSENSITIVE);
		if (b.sym == XKB_KEY_NoSymbol) { wlr_log(WLR_ERROR, "config:%d: unknown key '%s'", lineno, key); return false; }
		/* letters: bind the lower-case keysym (level 0) */
		b.sym = xkb_keysym_to_lower(b.sym);
	}
	char *act = rest, *arg = rest;
	while (*arg && !isspace((unsigned char)*arg)) arg++;
	if (*arg) *arg++ = 0;
	arg = trim(arg);
	b.action = parse_action(act);
	if (b.action == A_NONE) { wlr_log(WLR_ERROR, "config:%d: unknown action '%s'", lineno, act); return false; }
	if (b.action == A_EXEC) b.cmd = strdup(arg);
	else b.arg = atoi(arg);
	c->binds[c->nbinds++] = b;
	return true;
}

static bool load_config(struct server *s) {
	struct config c;
	memset(&c, 0, sizeof c);
	default_config(&c);
	read_system_keyboard(&c);
	char user[512] = "";
	const char *xdg = getenv("XDG_CONFIG_HOME"), *home = getenv("HOME");
	if (xdg && *xdg) snprintf(user, sizeof user, "%s/magma-wm/config", xdg);
	else if (home) snprintf(user, sizeof user, "%s/.config/magma-wm/config", home);
	const char *paths[] = {getenv("MAGMA_WM_CONFIG"), user, "/etc/xdg/magma-wm/config", "/usr/share/magma-wm/config"};
	FILE *f = NULL;
	for (size_t i = 0; i < 4 && !f; i++) {
		if (paths[i] && *paths[i] && (f = fopen(paths[i], "r"))) c.path = strdup(paths[i]);
	}
	if (f) {
		char line[1024];
		int lineno = 0;
		while (fgets(line, sizeof line, f)) {
			lineno++;
			char *p = trim(line);
			if (!*p || *p == '#') continue;
			char *val = p;
			while (*val && !isspace((unsigned char)*val)) val++;
			if (*val) *val++ = 0;
			val = trim(val);
			if (!strcmp(p, "bind")) {
				char *spec = val;
				char *rest = val;
				while (*rest && !isspace((unsigned char)*rest)) rest++;
				if (*rest) *rest++ = 0;
				parse_bind(&c, spec, trim(rest), lineno);
			} else if (!strcmp(p, "autostart") && c.nautostart < MAX_AUTOSTART) {
				c.autostart[c.nautostart++] = strdup(val);
			} else if (!strcmp(p, "border")) c.border = atoi(val);
			else if (!strcmp(p, "titlebar_height")) c.title_h = atoi(val);
			else if (!strcmp(p, "gap")) c.gap = atoi(val);
			else if (!strcmp(p, "color_active")) parse_color(val, c.active);
			else if (!strcmp(p, "color_inactive")) parse_color(val, c.inactive);
			else if (!strcmp(p, "color_title")) parse_color(val, c.title_bg);
			else if (!strcmp(p, "color_text")) parse_color(val, c.title_fg);
			else if (!strcmp(p, "font")) { free(c.font); c.font = strdup(val); }
			else if (!strcmp(p, "keyboard_layout")) { free(c.kb_layout); c.kb_layout = strdup(val); }
			else if (!strcmp(p, "keyboard_variant")) { free(c.kb_variant); c.kb_variant = strdup(val); }
			else if (!strcmp(p, "keyboard_options")) { free(c.kb_options); c.kb_options = strdup(val); }
			else if (!strcmp(p, "repeat_rate")) c.repeat_rate = atoi(val);
			else if (!strcmp(p, "repeat_delay")) c.repeat_delay = atoi(val);
			else if (!strcmp(p, "tap_to_click")) c.tap = !strcmp(val, "on") || !strcmp(val, "yes");
			else if (!strcmp(p, "natural_scroll")) c.natural_scroll = !strcmp(val, "on") || !strcmp(val, "yes");
			else if (!strcmp(p, "focus_follows_mouse")) c.focus_follows_mouse = !strcmp(val, "on") || !strcmp(val, "yes");
			else wlr_log(WLR_ERROR, "config:%d: unknown option '%s'", lineno, p);
		}
		fclose(f);
	} else {
		wlr_log(WLR_ERROR, "no config file found, using built-in defaults");
	}
	if (c.border < 0) c.border = 0;
	if (c.title_h < 16) c.title_h = 16;
	if (c.nbinds == 0) {    /* emergency bindings */
		char a[] = "SUPER+Return", b[] = "exec foot || magma-terminal || xterm";
		parse_bind(&c, a, b, 0);
		char a2[] = "SUPER+SHIFT+e", b2[] = "exit";
		parse_bind(&c, a2, b2, 0);
	}
	free_config(&s->cfg);
	s->cfg = c;
	struct view *v;
	wl_list_for_each(v, &s->views, link) { v->title_w = -2; view_update_deco(v); }
	return f != NULL;
}

/* ------------------------------------------------------------ IPC */

static void json_str(FILE *f, const char *s) {
	fputc('"', f);
	for (; s && *s; s++) {
		unsigned char ch = *s;
		if (ch == '"' || ch == '\\') { fputc('\\', f); fputc(ch, f); }
		else if (ch == '\n') fputs("\\n", f);
		else if (ch < 0x20) fprintf(f, "\\u%04x", ch);
		else fputc(ch, f);
	}
	fputc('"', f);
}

static char *ipc_state(struct server *s) {
	char *buf = NULL;
	size_t len = 0;
	FILE *f = open_memstream(&buf, &len);
	fprintf(f, "{\"workspace\":%d,\"tiling\":%s,\"focused\":%u,\"windows\":[",
		s->ws, s->ws_tiling[s->ws] ? "true" : "false", s->focused ? s->focused->id : 0);
	bool first = true;
	struct view *v;
	wl_list_for_each_reverse(v, &s->views, link) {
		if (!v->mapped) continue;
		fprintf(f, "%s{\"id\":%u,\"app_id\":", first ? "" : ",", v->id);
		json_str(f, view_app_id(v));
		fputs(",\"title\":", f);
		json_str(f, view_title(v));
		fprintf(f, ",\"workspace\":%d,\"focused\":%s,\"minimized\":%s,\"maximized\":%s,\"fullscreen\":%s,"
			"\"xwayland\":%s,\"ssd\":%s,\"x\":%d,\"y\":%d,\"width\":%d,\"height\":%d}",
			v->ws, v == s->focused ? "true" : "false", v->minimized ? "true" : "false",
			v->maximized ? "true" : "false", v->fullscreen ? "true" : "false",
			v->type == VIEW_X11 ? "true" : "false", v->ssd ? "true" : "false", v->x, v->y, v->w, v->h);
		first = false;
	}
	fputs("],\"occupied\":[", f);
	first = true;
	for (int i = 1; i <= NWS; i++) {
		bool occ = false;
		wl_list_for_each(v, &s->views, link) if (v->mapped && v->ws == i) occ = true;
		if (occ) { fprintf(f, "%s%d", first ? "" : ",", i); first = false; }
	}
	fputs("]}", f);
	fclose(f);
	return buf;
}

static void ipc_client_free(struct ipc_client *c) {
	wl_event_source_remove(c->src);
	close(c->fd);
	wl_list_remove(&c->link);
	free(c);
}

static void ipc_write(struct ipc_client *c, const char *s) {
	size_t n = strlen(s);
	while (n) {
		ssize_t w = write(c->fd, s, n);
		if (w <= 0) { if (errno == EINTR) continue; return; }
		s += w; n -= w;
	}
}

static void ipc_flush_event(void *data) {
	struct server *s = data;
	s->ipc_idle = NULL;
	char *st = NULL;
	struct ipc_client *c, *tmp;
	wl_list_for_each_safe(c, tmp, &s->ipc_clients, link) {
		if (!c->subscribed) continue;
		if (!st) st = ipc_state(s);
		ipc_write(c, st);
		ipc_write(c, "\n");
	}
	free(st);
}

static struct view *view_by_id(struct server *s, uint32_t id) {
	struct view *v;
	wl_list_for_each(v, &s->views, link) if (v->id == id && v->mapped) return v;
	return NULL;
}

static void ipc_command(struct ipc_client *c, char *line) {
	struct server *s = c->server;
	char *cmd = trim(line), *arg = cmd;
	while (*arg && !isspace((unsigned char)*arg)) arg++;
	if (*arg) *arg++ = 0;
	arg = trim(arg);
	if (!strcmp(cmd, "state") || !strcmp(cmd, "windows")) {
		char *st = ipc_state(s);
		ipc_write(c, st); ipc_write(c, "\n");
		free(st);
		return;
	}
	if (!strcmp(cmd, "subscribe")) {
		c->subscribed = true;
		char *st = ipc_state(s);
		ipc_write(c, st); ipc_write(c, "\n");
		free(st);
		return;
	}
	if (!strcmp(cmd, "version")) { ipc_write(c, "{\"version\":\"" VERSION "\"}\n"); return; }
	if (!strcmp(cmd, "env")) {
		char out[512];
		snprintf(out, sizeof out, "{\"WAYLAND_DISPLAY\":\"%s\",\"DISPLAY\":\"%s\"}\n",
			getenv("WAYLAND_DISPLAY") ? getenv("WAYLAND_DISPLAY") : "", getenv("DISPLAY") ? getenv("DISPLAY") : "");
		ipc_write(c, out);
		return;
	}
	if (!strcmp(cmd, "focus") || !strcmp(cmd, "close-id") || !strcmp(cmd, "minimize-id") || !strcmp(cmd, "toggle")) {
		struct view *v = view_by_id(s, strtoul(arg, NULL, 10));
		if (!v) { ipc_write(c, "{\"ok\":false,\"error\":\"no such window\"}\n"); return; }
		if (!strcmp(cmd, "focus")) focus_view(v, true);
		else if (!strcmp(cmd, "close-id")) view_close(v);
		else if (!strcmp(cmd, "minimize-id")) view_minimize(v);
		else if (v == s->focused && !v->minimized) view_minimize(v);   /* dock click on the active window */
		else focus_view(v, true);
		ipc_write(c, "{\"ok\":true}\n");
		return;
	}
	if (!strcmp(cmd, "dpms")) { set_outputs_power(s, strcmp(arg, "off") != 0); ipc_write(c, "{\"ok\":true}\n"); return; }
	enum action a = parse_action(cmd);
	if (a == A_NONE) { ipc_write(c, "{\"ok\":false,\"error\":\"unknown command\"}\n"); return; }
	run_action(s, a, atoi(arg), arg);
	ipc_write(c, "{\"ok\":true}\n");
}

static int ipc_client_readable(int fd, uint32_t mask, void *data) {
	struct ipc_client *c = data;
	if (mask & (WL_EVENT_HANGUP | WL_EVENT_ERROR)) { ipc_client_free(c); return 0; }
	ssize_t n = read(fd, c->buf + c->len, sizeof c->buf - 1 - c->len);
	if (n <= 0) { if (n < 0 && errno == EAGAIN) return 0; ipc_client_free(c); return 0; }
	c->len += n;
	c->buf[c->len] = 0;
	char *nl;
	while ((nl = memchr(c->buf, '\n', c->len))) {
		*nl = 0;
		ipc_command(c, c->buf);
		size_t used = nl + 1 - c->buf;
		memmove(c->buf, nl + 1, c->len - used);
		c->len -= used;
		c->buf[c->len] = 0;
	}
	if (c->len == sizeof c->buf - 1) c->len = 0;   /* overlong line: drop */
	return 0;
}

static int ipc_accept(int fd, uint32_t mask, void *data) {
	struct server *s = data;
	int cfd = accept4(fd, NULL, NULL, SOCK_NONBLOCK | SOCK_CLOEXEC);
	if (cfd < 0) return 0;
	struct ipc_client *c = xcalloc(1, sizeof *c);
	c->server = s;
	c->fd = cfd;
	c->src = wl_event_loop_add_fd(s->loop, cfd, WL_EVENT_READABLE, ipc_client_readable, c);
	wl_list_insert(&s->ipc_clients, &c->link);
	return 0;
}

static bool ipc_init(struct server *s, const char *wl_socket) {
	const char *rt = getenv("XDG_RUNTIME_DIR");
	if (!rt) return false;
	snprintf(s->ipc_path, sizeof s->ipc_path, "%s/magma-wm.%s.sock", rt, wl_socket);
	unlink(s->ipc_path);
	s->ipc_fd = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
	struct sockaddr_un addr = {.sun_family = AF_UNIX};
	snprintf(addr.sun_path, sizeof addr.sun_path, "%s", s->ipc_path);
	if (bind(s->ipc_fd, (struct sockaddr *)&addr, sizeof addr) < 0 || listen(s->ipc_fd, 16) < 0) {
		wlr_log_errno(WLR_ERROR, "IPC socket");
		return false;
	}
	chmod(s->ipc_path, 0600);
	wl_event_loop_add_fd(s->loop, s->ipc_fd, WL_EVENT_READABLE, ipc_accept, s);
	setenv("MAGMA_WM_SOCK", s->ipc_path, true);
	return true;
}

/* ------------------------------------------------------------ main */

static int handle_signal(int sig, void *data) {
	struct server *s = data;
	if (sig == SIGHUP) { load_config(s); apply_keyboard_config(s); arrange_all(s); }
	else wl_display_terminate(s->display);
	return 0;
}

static void usage(void) {
	printf("magma-wm %s — the Magma Desktop compositor\n\n"
		"  magma-wm                 start (from a TTY or a display manager)\n"
		"  magma-wm -c FILE         use another config file\n"
		"  magma-wm -s CMD          run CMD after start (besides the config's autostart)\n"
		"  magma-wm -d              debug logging\n\n"
		"Config: ~/.config/magma-wm/config  (default /etc/xdg/magma-wm/config)\n"
		"Control: magmactl  (IPC socket in $MAGMA_WM_SOCK)\n", VERSION);
}

int main(int argc, char **argv) {
	char *startup = NULL;
	enum wlr_log_importance lvl = WLR_ERROR;
	int opt;
	while ((opt = getopt(argc, argv, "c:s:dhv")) != -1) {
		switch (opt) {
		case 'c': setenv("MAGMA_WM_CONFIG", optarg, true); break;
		case 's': startup = optarg; break;
		case 'd': lvl = WLR_DEBUG; break;
		case 'v': printf("magma-wm %s\n", VERSION); return 0;
		default: usage(); return opt == 'h' ? 0 : 1;
		}
	}
	wlr_log_init(lvl, NULL);
	signal(SIGPIPE, SIG_IGN);

	struct server s = {0};
	g_server = &s;
	s.ws = 1;
	wl_list_init(&s.views);
	wl_list_init(&s.layers);
	wl_list_init(&s.outputs);
	wl_list_init(&s.keyboards);
	wl_list_init(&s.ipc_clients);
	load_config(&s);

	s.display = wl_display_create();
	s.loop = wl_display_get_event_loop(s.display);
	s.backend = wlr_backend_autocreate(s.loop, &s.session);
	if (!s.backend) { wlr_log(WLR_ERROR, "failed to create backend"); return 1; }
	s.renderer = wlr_renderer_autocreate(s.backend);
	if (!s.renderer) { wlr_log(WLR_ERROR, "failed to create renderer"); return 1; }
	wlr_renderer_init_wl_display(s.renderer, s.display);
	s.allocator = wlr_allocator_autocreate(s.backend, s.renderer);
	if (!s.allocator) { wlr_log(WLR_ERROR, "failed to create allocator"); return 1; }

	s.compositor = wlr_compositor_create(s.display, 6, s.renderer);
	wlr_subcompositor_create(s.display);
	wlr_data_device_manager_create(s.display);
	wlr_primary_selection_v1_device_manager_create(s.display);
	wlr_data_control_manager_v1_create(s.display);
	wlr_ext_data_control_manager_v1_create(s.display, 1);
	wlr_viewporter_create(s.display);
	wlr_single_pixel_buffer_manager_v1_create(s.display);
	wlr_fractional_scale_manager_v1_create(s.display, 1);
	wlr_presentation_create(s.display, s.backend, 2);
	wlr_export_dmabuf_manager_v1_create(s.display);
	wlr_screencopy_manager_v1_create(s.display);

	s.output_layout = wlr_output_layout_create(s.display);
	wlr_xdg_output_manager_v1_create(s.display, s.output_layout);
	s.output_layout_change.notify = output_layout_change;
	wl_signal_add(&s.output_layout->events.change, &s.output_layout_change);
	s.new_output.notify = new_output;
	wl_signal_add(&s.backend->events.new_output, &s.new_output);
	s.output_mgr = wlr_output_manager_v1_create(s.display);
	s.output_apply.notify = output_apply;
	wl_signal_add(&s.output_mgr->events.apply, &s.output_apply);
	s.output_test.notify = output_test;
	wl_signal_add(&s.output_mgr->events.test, &s.output_test);
	s.power_mgr = wlr_output_power_manager_v1_create(s.display);
	s.power_set_mode.notify = power_set_mode;
	wl_signal_add(&s.power_mgr->events.set_mode, &s.power_set_mode);

	s.scene = wlr_scene_create();
	s.scene_layout = wlr_scene_attach_output_layout(s.scene, s.output_layout);
	struct wlr_scene_tree *root = &s.scene->tree;
	s.l_bg = wlr_scene_tree_create(root);
	s.l_bottom = wlr_scene_tree_create(root);
	s.l_windows = wlr_scene_tree_create(root);
	s.l_top = wlr_scene_tree_create(root);
	s.l_fullscreen = wlr_scene_tree_create(root);
	s.l_unmanaged = wlr_scene_tree_create(root);
	s.l_overlay = wlr_scene_tree_create(root);
	s.l_popups = wlr_scene_tree_create(root);
	s.l_drag = wlr_scene_tree_create(root);
	s.l_lock = wlr_scene_tree_create(root);
	wlr_scene_node_set_enabled(&s.l_lock->node, false);
	for (int i = 1; i <= NWS; i++) {
		s.ws_tree[i] = wlr_scene_tree_create(s.l_windows);
		s.ws_fs[i] = wlr_scene_tree_create(s.l_fullscreen);
		wlr_scene_node_set_enabled(&s.ws_tree[i]->node, i == 1);
		wlr_scene_node_set_enabled(&s.ws_fs[i]->node, i == 1);
	}

	s.xdg_shell = wlr_xdg_shell_create(s.display, 6);
	s.new_xdg_toplevel.notify = new_xdg_toplevel;
	wl_signal_add(&s.xdg_shell->events.new_toplevel, &s.new_xdg_toplevel);
	s.new_xdg_popup.notify = new_xdg_popup;
	wl_signal_add(&s.xdg_shell->events.new_popup, &s.new_xdg_popup);
	s.layer_shell = wlr_layer_shell_v1_create(s.display, 4);
	s.new_layer_surface.notify = new_layer_surface;
	wl_signal_add(&s.layer_shell->events.new_surface, &s.new_layer_surface);

	s.xdg_deco_mgr = wlr_xdg_decoration_manager_v1_create(s.display);
	s.new_xdg_deco.notify = new_xdg_deco;
	wl_signal_add(&s.xdg_deco_mgr->events.new_toplevel_decoration, &s.new_xdg_deco);
	s.kde_deco_mgr = wlr_server_decoration_manager_create(s.display);
	wlr_server_decoration_manager_set_default_mode(s.kde_deco_mgr, WLR_SERVER_DECORATION_MANAGER_MODE_SERVER);
	s.new_kde_deco.notify = new_kde_deco;
	wl_signal_add(&s.kde_deco_mgr->events.new_decoration, &s.new_kde_deco);

	s.cursor = wlr_cursor_create();
	wlr_cursor_attach_output_layout(s.cursor, s.output_layout);
	const char *ctheme = getenv("XCURSOR_THEME");
	const char *csize = getenv("XCURSOR_SIZE");
	s.cursor_mgr = wlr_xcursor_manager_create(ctheme, csize ? atoi(csize) : 24);
	s.cursor_motion.notify = cursor_motion;
	wl_signal_add(&s.cursor->events.motion, &s.cursor_motion);
	s.cursor_motion_abs.notify = cursor_motion_abs;
	wl_signal_add(&s.cursor->events.motion_absolute, &s.cursor_motion_abs);
	s.cursor_button.notify = cursor_button;
	wl_signal_add(&s.cursor->events.button, &s.cursor_button);
	s.cursor_axis.notify = cursor_axis;
	wl_signal_add(&s.cursor->events.axis, &s.cursor_axis);
	s.cursor_frame.notify = cursor_frame;
	wl_signal_add(&s.cursor->events.frame, &s.cursor_frame);
	s.cursor_shape_mgr = wlr_cursor_shape_manager_v1_create(s.display, 1);
	s.cursor_shape.notify = cursor_shape;
	wl_signal_add(&s.cursor_shape_mgr->events.request_set_shape, &s.cursor_shape);

	wl_list_init(&s.keyboards);
	s.new_input.notify = new_input;
	wl_signal_add(&s.backend->events.new_input, &s.new_input);
	s.seat = wlr_seat_create(s.display, "seat0");
	s.request_cursor.notify = request_cursor;
	wl_signal_add(&s.seat->events.request_set_cursor, &s.request_cursor);
	s.pointer_focus_change.notify = pointer_focus_change;
	wl_signal_add(&s.seat->pointer_state.events.focus_change, &s.pointer_focus_change);
	s.request_set_selection.notify = request_set_selection;
	wl_signal_add(&s.seat->events.request_set_selection, &s.request_set_selection);
	s.request_set_primary.notify = request_set_primary;
	wl_signal_add(&s.seat->events.request_set_primary_selection, &s.request_set_primary);
	s.request_start_drag.notify = request_start_drag;
	wl_signal_add(&s.seat->events.request_start_drag, &s.request_start_drag);
	s.start_drag.notify = start_drag;
	wl_signal_add(&s.seat->events.start_drag, &s.start_drag);

	s.idle_notifier = wlr_idle_notifier_v1_create(s.display);
	s.idle_inhibit = wlr_idle_inhibit_v1_create(s.display);
	s.new_inhibitor.notify = new_inhibitor;
	wl_signal_add(&s.idle_inhibit->events.new_inhibitor, &s.new_inhibitor);
	s.relative_pointer = wlr_relative_pointer_manager_v1_create(s.display);
	s.constraints = wlr_pointer_constraints_v1_create(s.display);
	s.new_constraint.notify = new_constraint;
	wl_signal_add(&s.constraints->events.new_constraint, &s.new_constraint);
	s.activation = wlr_xdg_activation_v1_create(s.display);
	s.request_activate.notify = request_activate;
	wl_signal_add(&s.activation->events.request_activate, &s.request_activate);
	s.lock_mgr = wlr_session_lock_manager_v1_create(s.display);
	s.new_lock.notify = new_lock;
	wl_signal_add(&s.lock_mgr->events.new_lock, &s.new_lock);

	if (wlr_renderer_is_pixman(s.renderer)) setenv("XWAYLAND_NO_GLAMOR", "1", false);
	s.xwayland = wlr_xwayland_create(s.display, s.compositor, true);
	if (s.xwayland) {
		s.xwayland_ready.notify = xwayland_ready;
		wl_signal_add(&s.xwayland->events.ready, &s.xwayland_ready);
		s.new_xwayland_surface.notify = new_xwayland_surface;
		wl_signal_add(&s.xwayland->events.new_surface, &s.new_xwayland_surface);
		setenv("DISPLAY", s.xwayland->display_name, true);
	} else {
		wlr_log(WLR_ERROR, "XWayland unavailable: X11 apps won't run");
		unsetenv("DISPLAY");
	}

	const char *sock = wl_display_add_socket_auto(s.display);
	if (!sock) { wlr_backend_destroy(s.backend); return 1; }
	if (!wlr_backend_start(s.backend)) {
		wlr_backend_destroy(s.backend);
		wl_display_destroy(s.display);
		return 1;
	}
	setenv("WAYLAND_DISPLAY", sock, true);
	setenv("XDG_CURRENT_DESKTOP", "Magma", false);
	setenv("XDG_SESSION_TYPE", "wayland", true);
	ipc_init(&s, sock);
	wl_event_loop_add_signal(s.loop, SIGTERM, handle_signal, &s);
	wl_event_loop_add_signal(s.loop, SIGINT, handle_signal, &s);
	wl_event_loop_add_signal(s.loop, SIGHUP, handle_signal, &s);
	/* SIGCHLD stays default: Xwayland (and its xkbcomp) must be able to wait for children */

	wlr_cursor_set_xcursor(s.cursor, s.cursor_mgr, "default");
	for (int i = 0; i < s.cfg.nautostart; i++) spawn(s.cfg.autostart[i]);
	if (startup) spawn(startup);
	wlr_log(WLR_INFO, "magma-wm %s on WAYLAND_DISPLAY=%s DISPLAY=%s (config %s)", VERSION, sock,
		s.xwayland ? s.xwayland->display_name : "-", s.cfg.path ? s.cfg.path : "built-in");
	wl_display_run(s.display);

	if (s.ipc_fd > 0) { close(s.ipc_fd); unlink(s.ipc_path); }
	wl_display_destroy_clients(s.display);
	/* wlroots asserts that nobody still listens to an object it destroys: detach first */
	if (s.xwayland) {
		wl_list_remove(&s.xwayland_ready.link);
		wl_list_remove(&s.new_xwayland_surface.link);
		wlr_xwayland_destroy(s.xwayland);
	}
	struct wl_listener *server_listeners[] = {
		&s.output_layout_change, &s.new_output, &s.output_apply, &s.output_test, &s.power_set_mode,
		&s.new_xdg_toplevel, &s.new_xdg_popup, &s.new_layer_surface, &s.new_xdg_deco, &s.new_kde_deco,
		&s.cursor_motion, &s.cursor_motion_abs, &s.cursor_button, &s.cursor_axis, &s.cursor_frame,
		&s.cursor_shape, &s.new_input, &s.request_cursor, &s.pointer_focus_change,
		&s.request_set_selection, &s.request_set_primary, &s.request_start_drag, &s.start_drag,
		&s.new_inhibitor, &s.new_constraint, &s.request_activate, &s.new_lock,
	};
	for (size_t i = 0; i < sizeof server_listeners / sizeof *server_listeners; i++)
		if (server_listeners[i]->link.next) wl_list_remove(&server_listeners[i]->link);
	/* the scene goes first: outputs destroyed later by the backend must not touch its nodes */
	struct output *o;
	wl_list_for_each(o, &s.outputs, link) o->lock_bg = NULL;
	wlr_scene_node_destroy(&s.scene->tree.node);
	wlr_xcursor_manager_destroy(s.cursor_mgr);
	wlr_cursor_destroy(s.cursor);
	wlr_allocator_destroy(s.allocator);
	wlr_renderer_destroy(s.renderer);
	wlr_backend_destroy(s.backend);
	wl_display_destroy(s.display);
	free_config(&s.cfg);
	return 0;
}
