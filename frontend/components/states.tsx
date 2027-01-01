export function ErrorNote({ message }: { message: string }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-2xl bg-red-100 p-4 text-sm text-red-900">
      {message}
    </p>
  );
}

export function Loading() {
  return <p role="status" className="p-4 text-sm text-neutral-600 dark:text-neutral-400">Loading…</p>;
}

export const roleLabel = (role: string) =>
  role.split("_").map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");
