import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SESSION, fakeApi, project, renderApp, type Routes } from "@/test-utils/app";
import { RequireSession } from "@/features/session/require-session";
import { ProjectKnowledge } from "./knowledge";
import { DocumentReader, suggestionToRule } from "./document-reader";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/projects",
}));

const PID = "7c2b3c3e-0000-4000-8000-000000000001";
const DOC = "doc_00000000000000aa";
const SIGNED_IN: Routes = {
  "GET /auth/session": { status: 200, body: SESSION },
  [`GET /projects/${PID}`]: { status: 200, body: project() },
};

function doc(over: Record<string, unknown> = {}) {
  return {
    document_id: DOC,
    project_id: PID,
    filename: "guide.pdf",
    size_bytes: 20480,
    state: "indexed",
    version: 1,
    error: null,
    pages: 4,
    pages_without_text: 1,
    chunk_count: 3,
    suggestions: [
      {
        kind: "prohibited_visual",
        text: "Footage must not show competitor soft-drink cans, bottles or vending machines.",
        page: 2,
      },
    ],
    created_at: "2026-12-19T09:00:00Z",
    updated_at: "2026-12-19T09:00:00Z",
    indexed_at: "2026-12-19T09:00:05Z",
    ...over,
  };
}

function signedIn(routes: Routes, ui: React.ReactNode) {
  const api = fakeApi({ ...SIGNED_IN, ...routes });
  renderApp(<RequireSession>{ui}</RequireSession>);
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("project knowledge", () => {
  it("lists documents with their real indexing state", async () => {
    signedIn(
      {
        [`GET /projects/${PID}/documents`]: {
          status: 200,
          body: {
            items: [
              doc(),
              doc({
                document_id: "doc_00000000000000bb",
                filename: "locked.pdf",
                state: "failed",
                version: 0,
                error: "Password-protected PDFs are not supported.",
              }),
            ],
            max_documents: 50,
          },
        },
      },
      <ProjectKnowledge projectId={PID} />,
    );
    const list = await screen.findByRole("list", { name: "Documents" });
    expect(within(list).getByText("Indexed")).toBeInTheDocument();
    expect(within(list).getByText(/4 pages \(1 without text\)/)).toBeInTheDocument();
    expect(
      within(list).getByText("Password-protected PDFs are not supported."),
    ).toBeInTheDocument();
  });

  it("refuses an unsupported file locally and uploads a PDF as multipart", async () => {
    const api = signedIn(
      {
        [`GET /projects/${PID}/documents`]: { status: 200, body: { items: [], max_documents: 50 } },
        [`POST /projects/${PID}/documents`]: {
          status: 201,
          body: doc({ state: "queued", version: 0 }),
        },
      },
      <ProjectKnowledge projectId={PID} />,
    );
    expect(await screen.findByText("No guideline documents yet")).toBeInTheDocument();
    const input = screen.getByLabelText("Upload a guideline document");
    await userEvent.upload(input, new File(["x"], "guide.docx"), { applyAccept: false });
    expect(screen.getByText("Choose a PDF, a .txt or a .md file.")).toBeInTheDocument();
    await userEvent.upload(input, new File(["%PDF-1.4"], "guide.pdf", { type: "application/pdf" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST")).toBe(true));
    const call = api.calls.find((c) => c.method === "POST");
    expect(call?.init.body).toBeInstanceOf(FormData);
    expect((call?.init.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  });

  it("search cites page and file, and abstains rather than showing a weak match", async () => {
    signedIn(
      {
        [`GET /projects/${PID}/documents`]: {
          status: 200,
          body: { items: [doc()], max_documents: 50 },
        },
        [`GET /projects/${PID}/knowledge/search?q=competitor+cans&k=5`]: {
          status: 200,
          body: {
            query: "competitor cans",
            abstained: false,
            min_score: 1.2,
            retrieval: "keyword",
            items: [
              {
                document_id: DOC,
                filename: "guide.pdf",
                version: 1,
                page: 2,
                start: 0,
                end: 80,
                text: "Footage must not show competitor soft-drink cans.",
                score: 2.4,
              },
            ],
          },
        },
        [`GET /projects/${PID}/knowledge/search?q=revenue&k=5`]: {
          status: 200,
          body: {
            query: "revenue",
            abstained: true,
            min_score: 1.2,
            retrieval: "keyword",
            items: [],
          },
        },
      },
      <ProjectKnowledge projectId={PID} />,
    );
    const field = await screen.findByLabelText("What should the guidelines say about…");
    await userEvent.type(field, "competitor cans");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    const cited = await screen.findByRole("list", { name: "Cited passages" });
    expect(within(cited).getByRole("link", { name: "guide.pdf, page 2" })).toHaveAttribute(
      "href",
      `/projects/${PID}/knowledge/${DOC}#page-2`,
    );
    await userEvent.clear(field);
    await userEvent.type(field, "revenue");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByText(/relevant enough to cite/)).toBeInTheDocument();
  });

  it("says when a passage matched by meaning, and never shows similarity as a percentage", async () => {
    signedIn(
      {
        [`GET /projects/${PID}/documents`]: {
          status: 200,
          body: {
            items: [doc({ embedding_model: "BAAI/bge-small-en-v1.5@aa8f8b0" })],
            max_documents: 50,
          },
        },
        [`GET /projects/${PID}/knowledge/search?q=beer+near+our+drink&k=5`]: {
          status: 200,
          body: {
            query: "beer near our drink",
            abstained: false,
            min_score: 1.2,
            retrieval: "hybrid",
            min_similarity: 0.58,
            items: [
              {
                document_id: DOC,
                filename: "guide.pdf",
                version: 1,
                page: 2,
                start: 0,
                end: 80,
                text: "Do not show alcohol in any scene featuring the product.",
                score: 0,
                similarity: 0.6151,
                match: "semantic",
              },
            ],
          },
        },
      },
      <ProjectKnowledge projectId={PID} />,
    );
    expect(await screen.findByText(/searchable by meaning/)).toBeInTheDocument();
    await userEvent.type(
      await screen.findByLabelText("What should the guidelines say about…"),
      "beer near our drink",
    );
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    const cited = await screen.findByRole("list", { name: "Cited passages" });
    expect(within(cited).getByText(/Matched by meaning/)).toBeInTheDocument();
    expect(screen.getByText(/Ranked by keywords and by meaning/)).toBeInTheDocument();
    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
  });

  it("a legacy assignee cannot see the owner's documents", async () => {
    signedIn(
      { [`GET /projects/${PID}`]: { status: 200, body: project({ access: "assigned" }) } },
      <ProjectKnowledge projectId={PID} />,
    );
    expect(await screen.findByText(/Only the project’s owner/)).toBeInTheDocument();
  });
});

describe("document reader", () => {
  it("shows the extracted text by page, says what OCR cannot do, and lists suggestions", async () => {
    signedIn(
      {
        [`GET /projects/${PID}/documents/${DOC}`]: { status: 200, body: doc() },
        [`GET /projects/${PID}/documents/${DOC}/passages`]: {
          status: 200,
          body: {
            document_id: DOC,
            version: 1,
            items: [
              {
                document_id: DOC,
                filename: "guide.pdf",
                version: 1,
                page: 1,
                start: 0,
                end: 40,
                text: "Northwind Cola brand guidelines.",
              },
              {
                document_id: DOC,
                filename: "guide.pdf",
                version: 1,
                page: 2,
                start: 0,
                end: 80,
                text: "Competitor policy.",
              },
            ],
          },
        },
        "GET /policies?lifecycle=active": { status: 200, body: { items: [] } },
      },
      <DocumentReader projectId={PID} documentId={DOC} />,
    );
    expect(await screen.findByRole("article", { name: "Page 2" })).toHaveAttribute("id", "page-2");
    expect(screen.getByText(/does not run OCR/)).toBeInTheDocument();
    expect(screen.getByText(/competitor soft-drink cans/)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Create a brand policy" })).toBeInTheDocument();
  });

  it("a document still indexing says so", async () => {
    signedIn(
      {
        [`GET /projects/${PID}/documents/${DOC}`]: {
          status: 200,
          body: doc({ state: "parsing", version: 0, suggestions: [] }),
        },
      },
      <DocumentReader projectId={PID} documentId={DOC} />,
    );
    expect(await screen.findByText(/once indexing finishes/)).toBeInTheDocument();
  });

  it("another account's document reads as not found", async () => {
    signedIn(
      {
        [`GET /projects/${PID}/documents/${DOC}`]: {
          status: 404,
          body: { detail: "x", code: "document_not_found" },
        },
      },
      <DocumentReader projectId={PID} documentId={DOC} />,
    );
    expect(await screen.findByText(/no document at this address/)).toBeInTheDocument();
  });
});

describe("suggestionToRule", () => {
  it("makes a valid draft rule: bounded, one line, no refused characters, page cited", () => {
    const rule = suggestionToRule(
      {
        kind: "prohibited_visual",
        text: `Never use {braces} or <tags> ${"x".repeat(300)}`,
        page: 3,
      },
      "guide`.pdf",
    );
    expect(rule.title.length).toBeLessThanOrEqual(120);
    expect(rule.description.length).toBeLessThanOrEqual(400);
    expect(`${rule.title}${rule.description}`).not.toMatch(/[`<>{}]/);
    expect(rule.description).toContain("page 3");
    expect(rule.kind).toBe("prohibited_visual");
  });
});
