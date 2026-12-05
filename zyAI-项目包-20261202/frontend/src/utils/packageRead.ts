import type {
  ContentPackageIdentitySnapshot,
  ContentCitation,
  MarketingContentPackageDetail,
  MarketingContentPackageList,
  MarketingContentPackageNode,
} from "@/types/contentMarketing";

export class PackageContractError extends Error {
  constructor() {
    super("Package response is invalid");
    this.name = "PackageContractError";
  }
}

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new PackageContractError();
  return value as Record<string, unknown>;
}

function integer(value: unknown, minimum = 1): number {
  if (!Number.isInteger(value) || (value as number) < minimum) throw new PackageContractError();
  return value as number;
}

function text(value: unknown): string {
  if (typeof value !== "string") throw new PackageContractError();
  return value;
}

function nullableText(value: unknown): string | null {
  if (value === null) return null;
  return text(value);
}

function nullableStrings(value: unknown): string[] | null {
  if (value === null) return null;
  if (!Array.isArray(value) || value.some((item) => typeof item !== "string")) {
    throw new PackageContractError();
  }
  return value;
}

function parseIdentity(value: unknown) {
  const source = record(value);
  const profile = record(source.profile);
  const account = record(source.account);
  return {
    matrix_identity_version_id: integer(source.matrix_identity_version_id),
    matrix_identity_id: integer(source.matrix_identity_id),
    version: integer(source.version),
    name_snapshot: text(source.name_snapshot),
    platform: text(source.platform),
    profile: {
      positioning: nullableText(profile.positioning),
      persona: nullableText(profile.persona),
      tone: nullableText(profile.tone),
      audience: nullableText(profile.audience),
      columns: nullableStrings(profile.columns),
      ctas: nullableStrings(profile.ctas),
    },
    account: {
      platform_nickname: nullableText(account.platform_nickname),
      platform_avatar: nullableText(account.platform_avatar),
      status: nullableText(account.status),
    },
    created_at: text(source.created_at),
  };
}

function parseNode(value: unknown, taskId: number): MarketingContentPackageNode {
  const source = record(value);
  const id = integer(source.id);
  const matrixIdentityVersionId = integer(source.matrix_identity_version_id);
  const identity = parseIdentity(source.identity);
  if (integer(source.task_id) !== taskId || source.parent_package_id === id) {
    throw new PackageContractError();
  }
  if (identity.matrix_identity_version_id !== matrixIdentityVersionId) throw new PackageContractError();
  if (source.generated_dimensions_state !== "not_loaded") throw new PackageContractError();
  for (const key of ["content_angle", "opening_hook", "tone", "cta"] as const) {
    if (source[key] !== null) throw new PackageContractError();
  }
  return {
    id,
    task_id: taskId,
    target_id: integer(source.target_id),
    target_ordinal: integer(source.target_ordinal, 0),
    matrix_identity_version_id: matrixIdentityVersionId,
    playbook_version_id: integer(source.playbook_version_id),
    parent_package_id: source.parent_package_id === null ? null : integer(source.parent_package_id),
    version: integer(source.version),
    generation_type: text(source.generation_type),
    rewrite_type: nullableText(source.rewrite_type),
    status: text(source.status),
    identity,
    generated_dimensions_state: "not_loaded",
    content_angle: null,
    opening_hook: null,
    tone: null,
    cta: null,
    citation_state: "not_loaded",
    citations: null,
    actual_citation_count: null,
    created_at: text(source.created_at),
    confirmed_at: nullableText(source.confirmed_at),
  };
}

function parseCitation(value: unknown): ContentCitation {
  const source = record(value);
  return {
    id: integer(source.id),
    generation_id: text(source.generation_id),
    knowledge_base_id: integer(source.knowledge_base_id),
    knowledge_base_revision: integer(source.knowledge_base_revision),
    knowledge_document_id: integer(source.knowledge_document_id),
    knowledge_chunk_id: integer(source.knowledge_chunk_id),
    source_label: text(source.source_label),
    excerpt: text(source.excerpt),
    matched_fragment_count: integer(source.matched_fragment_count, 0),
    used_fragment_count: integer(source.used_fragment_count, 0),
    created_at: text(source.created_at),
  };
}

export interface PackageVersionTreeNode {
  package: MarketingContentPackageNode;
  depth: number;
}

export interface PackageVersionTree {
  matrix_identity_version_id: number;
  target_id: number;
  target_ordinal: number;
  identity: ContentPackageIdentitySnapshot;
  nodes: PackageVersionTreeNode[];
}

export function buildPackageVersionTrees(
  items: readonly MarketingContentPackageNode[],
): PackageVersionTree[] {
  const byId = new Map<number, MarketingContentPackageNode>();
  const byIdentity = new Map<number, MarketingContentPackageNode[]>();
  for (const item of items) {
    if (byId.has(item.id)) throw new PackageContractError();
    byId.set(item.id, item);
    const group = byIdentity.get(item.matrix_identity_version_id) ?? [];
    group.push(item);
    byIdentity.set(item.matrix_identity_version_id, group);
  }

  for (const item of items) {
    if (item.parent_package_id === null) continue;
    const parent = byId.get(item.parent_package_id);
    if (
      !parent
      || parent.task_id !== item.task_id
      || parent.target_id !== item.target_id
      || parent.matrix_identity_version_id !== item.matrix_identity_version_id
      || parent.identity.matrix_identity_id !== item.identity.matrix_identity_id
      || parent.version >= item.version
    ) throw new PackageContractError();
  }

  const trees = [...byIdentity.values()].map((group): PackageVersionTree => {
    const roots = group.filter((item) => item.parent_package_id === null);
    if (roots.length !== 1 || roots[0].version !== 1) throw new PackageContractError();
    const children = new Map<number, MarketingContentPackageNode[]>();
    for (const item of group) {
      if (item.parent_package_id === null) continue;
      const siblings = children.get(item.parent_package_id) ?? [];
      siblings.push(item);
      children.set(item.parent_package_id, siblings);
    }
    for (const siblings of children.values()) {
      siblings.sort((left, right) => left.version - right.version || left.id - right.id);
    }

    const nodes: PackageVersionTreeNode[] = [];
    const visiting = new Set<number>();
    const visited = new Set<number>();
    function visit(item: MarketingContentPackageNode, depth: number) {
      if (visiting.has(item.id) || visited.has(item.id)) throw new PackageContractError();
      visiting.add(item.id);
      nodes.push({ package: item, depth });
      for (const child of children.get(item.id) ?? []) visit(child, depth + 1);
      visiting.delete(item.id);
      visited.add(item.id);
    }
    visit(roots[0], 0);
    if (visited.size !== group.length) throw new PackageContractError();
    return {
      matrix_identity_version_id: roots[0].matrix_identity_version_id,
      target_id: roots[0].target_id,
      target_ordinal: roots[0].target_ordinal,
      identity: roots[0].identity,
      nodes,
    };
  });
  return trees.sort((left, right) => (
    left.target_ordinal - right.target_ordinal
    || left.matrix_identity_version_id - right.matrix_identity_version_id
  ));
}

export function parsePackageListResponse(value: unknown, taskId: number): MarketingContentPackageList {
  const source = record(value);
  if (!Array.isArray(source.items)) throw new PackageContractError();
  const items = source.items.map((item) => parseNode(item, taskId));
  const total = integer(source.total, 0);
  const page = integer(source.page);
  const pageSize = integer(source.page_size);
  if (page !== 1 || total !== items.length) throw new PackageContractError();
  buildPackageVersionTrees(items);
  return {
    items,
    total,
    page,
    page_size: pageSize,
  };
}

export function parsePackageDetailResponse(
  value: unknown,
  taskId: number,
  packageId: number,
): MarketingContentPackageDetail {
  const source = record(value);
  const node = parseNode(source, taskId);
  if (node.id !== packageId || source.citation_state !== "loaded" || !Array.isArray(source.citations)) {
    throw new PackageContractError();
  }
  const citations = source.citations.map(parseCitation);
  if (integer(source.actual_citation_count, 0) !== citations.length) throw new PackageContractError();
  return {
    ...node,
    content_json: record(source.content_json),
    generation_params_json: record(source.generation_params_json),
    compliance_json: record(source.compliance_json),
    similarity_json: record(source.similarity_json),
    citation_state: "loaded",
    citations,
    actual_citation_count: citations.length,
  };
}

export function createPackageRequestGate() {
  let revision = 0;
  return {
    begin(accountId: number, taskId: number) {
      return { revision: ++revision, accountId, taskId };
    },
    accepts(token: { revision: number; accountId: number; taskId: number }, accountId: number, taskId: number) {
      return token.revision === revision && token.accountId === accountId && token.taskId === taskId;
    },
    reset() {
      revision += 1;
    },
  };
}

export function packageFailureStatus(status: number | undefined): "forbidden" | "failed" {
  return status === 401 || status === 403 ? "forbidden" : "failed";
}
