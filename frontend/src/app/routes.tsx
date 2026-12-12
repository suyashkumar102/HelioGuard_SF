export type AppRoute =
  | "home"
  | "live"
  | "explainability"
  | "replay"
  | "verification"
  | "support";

export type DetailRoute = Exclude<AppRoute, "home">;

const paths: Record<AppRoute, string> = {
  home: "/",
  live: "/live",
  explainability: "/explainability",
  replay: "/replay",
  verification: "/verification",
  support: "/support",
};

export const appNavigation: { route: AppRoute; label: string }[] = [
  { route: "home", label: "Home" },
  { route: "live", label: "Live" },
  { route: "explainability", label: "Explainability" },
  { route: "replay", label: "Replay" },
  { route: "verification", label: "Verification" },
  { route: "support", label: "Support" },
];

export function readRoute(pathname: string): AppRoute {
  const path = pathname.replace(/\/+$/, "").toLowerCase() || "/";
  const route = (Object.entries(paths) as [AppRoute, string][]).find(([, routePath]) => routePath === path)?.[0];
  return route ?? "home";
}

export function routePath(route: AppRoute): string {
  return paths[route];
}
