# SecFig Atlas 点赞服务

前端通过 `GET /v1/stats` 一次取得所有有赞配图的三种计数。本人已赞列表使用 `GET /v1/mine`，设置点赞状态使用 `PUT /v1/like` 和 JSON 请求体 `{"id":"图号","liked":true}`。后两个请求使用 `Authorization: Bearer <浏览器随机 UUID>`，不接收客户端指定的总数或时间。

## 本地联调

从仓库根目录运行。Node.js 24 和 uv 即可，不需要 Cloudflare 登录。下面只使用本地 D1。

```sh
node -e "require('fs').writeFileSync('data/figure-ids.json', JSON.stringify(require('./data/figures.json').figures.map(f => f.figure_id)))"
npx wrangler@4.177.0 d1 migrations apply DB --local -c worker/wrangler.jsonc
uv run python -m pipeline.serve --port 8013
```

在另一个终端运行以下命令，打开 [本地画廊](http://127.0.0.1:8013/?likes=local)。切换浏览器配置文件可验证多用户计数。

```sh
npx wrangler@4.177.0 dev --local -c worker/wrangler.jsonc --var SITE:http://127.0.0.1:8013/ --port 8793
```

运行 `node --test tests/test_likes.cjs` 可使用内存 SQLite 测试迁移、滚动时间窗、去重及异常回滚。所有测试均不依赖线上 D1。

## 发布

仓库的 Pages 工作流随索引更新公开图号清单。只更新配图无需重新发布 Worker。修改服务端代码后，由对应账号的维护者在仓库根目录执行以下命令。先通过 `wrangler whoami` 核对账号，凭据留在维护者本机。

```sh
npx wrangler@4.177.0 d1 migrations apply DB --remote -c worker/wrangler.jsonc
npx wrangler@4.177.0 deploy -c worker/wrangler.jsonc
```

独立部署时先创建自己的 D1，并在 [Wrangler 配置](wrangler.jsonc) 中替换数据库名、ID、Worker 名称和带末尾斜线的站点根地址 `SITE`。随后在 [likesEndpoint](../web/js/likes.js) 中绑定自己的站点和 Worker 地址。配置中的数据库 ID 用于资源定位，不授予访问权。
