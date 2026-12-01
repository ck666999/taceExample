import { clearSessionStorage, configureApi, readToken } from "@ejqw/api-client";
import ElementPlus from "element-plus";
import * as ElementPlusIconsVue from "@element-plus/icons-vue";
import "element-plus/dist/index.css";
import { createPinia } from "pinia";
import Vant from "vant";
import "vant/lib/index.css";
import { createApp } from "vue";

import App from "./App.vue";
import router from "./router";

configureApi({
  baseUrl: import.meta.env.VITE_API_BASE ?? "/api/v1",
  getToken: () => readToken() ?? import.meta.env.VITE_DEV_TOKEN ?? null,
  onUnauthorized: () => {
    clearSessionStorage();
    if (!window.location.pathname.startsWith("/login")) {
      window.location.replace("/login");
    }
  },
});

const app = createApp(App);
app.use(createPinia());
app.use(router);
app.use(ElementPlus);
app.use(Vant);
// 注册 Element Plus 全部图标（供 TeacherLayout 菜单使用）
for (const [name, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(name, component);
}
app.mount("#app");
