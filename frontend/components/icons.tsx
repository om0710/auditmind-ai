const PATHS: Record<string, string> = {
  home: "M3 11 12 4l9 7v8a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM9 15c2 1.5 4 1.5 6 0",
  alert: "M12 4 2 20h20zM12 10v4M12 17.5v.5",
  check: "M4 12l5 5L20 6",
  store: "M4 10v10h16V10M3 10l2-6h14l2 6zM10 20v-5h4v5",
  link: "M6 8a3 3 0 1 0 0-.1M18 6a3 3 0 1 0 0-.1M14 19a3 3 0 1 0 0-.1M9 7.500l6-1M8 10l5 7M17 9l-2.500 7",
  bill: "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6",
  file: "M7 3h7l5 5v13H7zM14 3v5h5",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 3",
  users: "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21c0-4 3-6 7-6s7 2 7 6M17 5a3 3 0 0 1 0 6M18 15c2.500.500 4 2.500 4 6",
};

export function Icon({ name, className = "size-5" }: { name: string; className?: string }) {
  return (
    <svg aria-hidden viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7}
      strokeLinecap="round" strokeLinejoin="round" className={`shrink-0 ${className}`}>
      <path d={PATHS[name]} />
    </svg>
  );
}
