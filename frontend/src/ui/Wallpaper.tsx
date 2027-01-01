// Fixed backdrop: large rounded squares in one family of yellows.
export function Wallpaper() {
  return (
    <svg className="wallpaper" viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <rect className="wall-1" x="-160" y="250" width="620" height="620" rx="120" />
      <rect className="wall-2" x="930" y="-250" width="760" height="760" rx="148" />
      <rect className="wall-3" x="560" y="560" width="560" height="560" rx="108" />
      <rect className="wall-4" x="1230" y="610" width="300" height="300" rx="58" />
    </svg>
  );
}
