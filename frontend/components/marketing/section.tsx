/** Editorial section: mono number + serif heading in a 3/9 split (DESIGN.md §4). */
export function Section({
  id,
  number,
  label,
  title,
  intro,
  children,
}: {
  id: string;
  number: string;
  label: string;
  title: string;
  intro?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-title`}
      className="border-ink scroll-mt-6 border-t py-16 lg:py-24"
    >
      <div className="grid gap-6 lg:grid-cols-12 lg:gap-10">
        <p className="type-caption text-muted lg:col-span-3">
          § {number} — {label}
        </p>
        <div className="flex flex-col gap-8 lg:col-span-9">
          <div className="flex flex-col gap-4">
            <h2 id={`${id}-title`} className="type-h2 max-w-[22ch]">
              {title}
            </h2>
            {intro ? <div className="type-lede text-ink-2 max-w-prose">{intro}</div> : null}
          </div>
          {children}
        </div>
      </div>
    </section>
  );
}
