/** Left navigation contract. Domain menus come first. Knowledge Base follows in the mandated order, and
 * Check My Understanding is the last item in the whole menu. Tests enforce this order. */

export interface NavItem {
  label: string;
  to: string;
}
export interface NavSection {
  title: string;
  items: NavItem[];
}

export const DOMAIN_NAV: NavSection = {
  title: "Operations",
  items: [
    { label: "Dashboard", to: "/" },
    { label: "Coordination", to: "/coordination" },
    { label: "Approvals", to: "/approvals" },
    { label: "Resources", to: "/resources" },
    { label: "Transfers", to: "/transfers" },
    { label: "Audit", to: "/audit" },
    { label: "Ingestion", to: "/ingestion" },
    { label: "Break-glass", to: "/access" },
  ],
};

export const KB_ITEMS: NavItem[] = [
  { label: "Term glossary", to: "/kb/glossary" },
  { label: "About this Project", to: "/kb/about" },
  { label: "Tools & Frameworks", to: "/kb/tools" },
  { label: "Explain the Code", to: "/kb/explain" },
  { label: "API Reference", to: "/kb/api" },
];

export const CHECK_ITEM: NavItem = { label: "Check My Understanding", to: "/kb/check" };

export const KB_SECTION: NavSection = { title: "Knowledge Base", items: KB_ITEMS };

export function flatNav(): NavItem[] {
  return [...DOMAIN_NAV.items, ...KB_ITEMS, CHECK_ITEM];
}
