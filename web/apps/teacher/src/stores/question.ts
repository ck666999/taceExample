import { api } from "@ejqw/api-client";
import type { Question } from "@ejqw/api-client";
import { defineStore } from "pinia";

interface Filters {
  subject: string;
  grade: string;
  type: string;
  quality_status: string;
  keyword: string;
}

function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

function activeFilters(filters: Filters): Record<string, unknown> {
  const params: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(filters)) {
    if (value) params[key] = value;
  }
  return params;
}

export const useQuestionStore = defineStore("question", {
  state: () => ({
    items: [] as Question[],
    total: 0,
    page: 1,
    pageSize: 20,
    loading: false,
    filters: {
      subject: "",
      grade: "",
      type: "",
      quality_status: "",
      keyword: "",
    } as Filters,
  }),
  actions: {
    async fetch(): Promise<void> {
      this.loading = true;
      try {
        const data = await api.questions.list({
          page: this.page,
          page_size: this.pageSize,
          ...activeFilters(this.filters),
        });
        this.items = data.list;
        this.total = data.total;
      } finally {
        this.loading = false;
      }
    },
    resetFilters(): void {
      this.filters = {
        subject: "",
        grade: "",
        type: "",
        quality_status: "",
        keyword: "",
      };
      this.page = 1;
    },
    async remove(id: number): Promise<void> {
      await api.questions.remove(id);
      await this.fetch();
    },
    async publish(id: number): Promise<void> {
      await api.questions.publish(id);
      await this.fetch();
    },
    async archive(id: number): Promise<void> {
      await api.questions.archive(id);
      await this.fetch();
    },
    async exportQuestions(format: "xlsx" | "docx" = "xlsx"): Promise<void> {
      const { blob, filename } = await api.questions.export({
        format,
        ...activeFilters(this.filters),
      });
      triggerDownload(blob, filename);
    },
  },
});
