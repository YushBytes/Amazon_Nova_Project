import Link from "next/link";
import { Wordmark } from "@/components/shared/wordmark";
import { REPOSITORY_URL } from "@/lib/site";

export function SiteFooter() {
  return (
    <footer className="mx-auto max-w-(--container-marketing) px-5 pb-12 md:px-6 lg:px-10">
      <div className="border-ink flex flex-col gap-8 border-t pt-8 md:flex-row md:items-start md:justify-between">
        <div className="flex flex-col gap-3">
          <Wordmark />
          <p className="type-small text-muted max-w-sm">
            Video review for brand teams: every finding shown with its evidence, every correction
            approved by a person.
          </p>
        </div>
        <nav aria-label="Footer">
          <ul className="type-small flex flex-col gap-2">
            <li>
              <Link href="/#method" className="hover:underline">
                Method
              </Link>
            </li>
            <li>
              <Link href="/#architecture" className="hover:underline">
                Architecture
              </Link>
            </li>
            <li>
              <Link href="/status" className="hover:underline">
                System status
              </Link>
            </li>
            <li>
              <a
                href={REPOSITORY_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="hover:underline"
              >
                Source on GitHub<span className="sr-only"> (opens in a new tab)</span>
              </a>
            </li>
          </ul>
        </nav>
      </div>
      <p className="type-caption text-muted mt-10">
        Set in Newsreader and IBM Plex (SIL Open Font License) · Icons: Lucide (ISC)
      </p>
    </footer>
  );
}
