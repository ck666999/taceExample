import { api } from "@ejqw/api-client";
import type { KnowledgePoint, KnowledgePointCreate, KnowledgePointUpdate } from "@ejqw/api-client";
import { defineStore } from "pinia";

export const useKnowledgeStore = defineStore("knowledge", {
  state: () => ({
    items: [] as KnowledgePoint[],
    total: 0,
    page: 1,
    pageSize: 20,
    loading: false,
  }),
  actions: {
    async fetch(params?: { page?: number; page_size?: number; subject?: string }): Promise<void> {
      if (params?.page) this.page = params.page;
      if (params?.page_size) this.pageSize = params.page_size;
      this.loading = true;
      try {
        const data = await api.knowledgePoints.list({
          page: this.page,
          page_size: this.pageSize,
          ...(params?.subject ? { subject: params.subject } : {}),
        });
        this.items = data.list;
        this.total = data.total;
      } finally {
        this.loading = false;
      }
    },
    async create(body: KnowledgePointCreate): Promise<KnowledgePoint> {
      const created = await api.knowledgePoints.create(body);
      await this.fetch();
      return created;
    },
    async update(id: number, body: KnowledgePointUpdate): Promise<KnowledgePoint> {
      const updated = await api.knowledgePoints.update(id, body);
      await this.fetch();
      return updated;
    },
    async remove(id: number): Promise<void> {
      await api.knowledgePoints.remove(id);
      await this.fetch();
    },
  },
});
