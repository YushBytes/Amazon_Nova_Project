import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Wordmark } from "@/components/shared/wordmark";

export default function NotFound() {
  return (
    <main
      id="main"
      tabIndex={-1}
      className="mx-auto flex min-h-dvh max-w-(--container-prose) flex-col justify-center gap-6 px-5 outline-none"
    >
      <Wordmark />
      <p className="type-caption text-muted">404</p>
      <h1 className="type-h1">This page does not exist.</h1>
      <p className="type-body text-ink-2">
        The address may be mistyped, or the page belongs to a part of NovaFlow that is not built
        yet.
      </p>
      <div>
        <Button asChild>
          <Link href="/">Back to the home page</Link>
        </Button>
      </div>
    </main>
  );
}
