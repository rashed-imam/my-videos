package com.family.myvideos;

import java.net.URI;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Decides which addresses the app may open. */
final class Rules {
    private static final Pattern WATCH = Pattern.compile("^/watch/([\\w-]{11})$");
    private static final Pattern EMBED = Pattern.compile("^/embed/([^/]*)/?$");
    private static final Pattern YOUTUBE = Pattern.compile("(^|.*\\.)(youtube\\.com|youtu\\.be)$");

    private Rules() {}

    /** "192.168.1.5" becomes "http://192.168.1.5:8000", "videos.example.com" becomes "https://videos.example.com"; null if it is not an address. */
    static String server(String typed) {
        String text = typed.trim();
        boolean hasScheme = text.matches("(?i)https?://.*");
        URI uri = parse(hasScheme ? text : "http://" + text);
        if (uri == null || uri.getHost() == null) return null;
        int port = uri.getPort();
        String name = uri.getHost().toLowerCase();
        if (!hasScheme && port < 0 && name.contains(".") && !name.endsWith(".local") && !name.matches("[0-9.]+")) return "https://" + name;
        if (port < 0 && !hasScheme) port = 8000;
        return uri.getScheme().toLowerCase() + "://" + uri.getHost().toLowerCase() + (port < 0 ? "" : ":" + port);
    }

    /** True for pages of the family's own video page. */
    static boolean isHome(String server, String url) {
        URI a = parse(server), b = parse(url);
        return a != null && b != null && b.getHost() != null && a.getScheme().equalsIgnoreCase(b.getScheme())
                && a.getHost().equalsIgnoreCase(b.getHost()) && a.getPort() == b.getPort();
    }

    /** The video id of a /watch/ID page, or null. */
    static String videoId(String url) {
        URI uri = parse(url);
        Matcher m = uri == null || uri.getPath() == null ? null : WATCH.matcher(uri.getPath());
        return m != null && m.matches() ? m.group(1) : null;
    }

    /** Checks everything a page loads: no YouTube site, and no embed except the video being watched. */
    static boolean mayLoad(String url, String currentVideo) {
        URI uri = parse(url);
        if (uri == null || uri.getHost() == null) return !url.toLowerCase().startsWith("http") || !url.toLowerCase().contains("youtu");
        String host = uri.getHost().toLowerCase();
        if (YOUTUBE.matcher(host).matches()) return false;
        if (host.endsWith("youtube-nocookie.com") && uri.getPath() != null) {
            Matcher m = EMBED.matcher(uri.getPath());
            if (m.matches()) return m.group(1).equals(currentVideo);
        }
        return true;
    }

    private static URI parse(String url) {
        try {
            // Only scheme, host, port and path matter; queries may hold characters URI rejects
            return new URI(url.split("[?#]", 2)[0]);
        } catch (Exception e) {
            return null;
        }
    }
}
