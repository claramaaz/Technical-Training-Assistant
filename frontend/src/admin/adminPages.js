// The admin screens (P7-36; brief section 6), in the order of the top navigation.
//
// Each page is described here once: what it is for and which requirement it implements. A page whose
// ticket is not done yet shows what it will do, because the brief asks that "a person who did not
// build this system" can run the admin side: even an unfinished page explains itself.
// load: downloads the page; called when it is opened, or when the pointer reaches its link.
export const ADMIN_PAGES = [
  {
    path: "/admin/sources",
    load: () => import("./Sources.jsx"),
    title: "Sources",
    requirement: "FR-001, FR-008 · UC-01, UC-10 · BR-001",
    purpose: "Load FAA handbooks, follow their ingestion, and re-index the search after a correction.",
  },
  {
    path: "/admin/qa",
    load: () => import("./QaQueue.jsx"),
    title: "QA queue",
    requirement: "FR-003 · UC-03, UC-04",
    purpose: "Check figures that learners reported or that extraction marked for review, compare them with the handbook page, then confirm, correct or remove them.",
  },
  {
    path: "/admin/coverage",
    load: () => import("./Coverage.jsx"),
    title: "Coverage",
    requirement: "FR-006 · UC-08",
    purpose: "See, for each handbook and chapter, how many pages were processed and how well their figures were extracted. Open a chapter to check its figures.",
  },
  {
    path: "/admin/analytics",
    load: () => import("./Analytics.jsx"),
    title: "Analytics",
    requirement: "FR-007, FR-010 · UC-09",
    purpose: "See how much the assistant is used, how fast it answers, where it fails, and which answers learners rated bad.",
  },
];
