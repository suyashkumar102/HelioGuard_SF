import type { AnchorHTMLAttributes, MouseEvent } from "react";
import { routePath, type AppRoute } from "./routes";

interface RouteLinkProps extends Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "href"> {
  to: AppRoute;
  onNavigate: (route: AppRoute) => void;
}

export default function RouteLink({ to, onNavigate, onClick, target, ...props }: RouteLinkProps) {
  const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event);
    if (
      event.defaultPrevented
      || event.button !== 0
      || event.metaKey
      || event.ctrlKey
      || event.shiftKey
      || event.altKey
      || (target && target !== "_self")
    ) return;
    event.preventDefault();
    onNavigate(to);
  };

  return <a {...props} href={routePath(to)} target={target} onClick={handleClick} />;
}
