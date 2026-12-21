import {useSyncExternalStore} from 'react'
const dictionary:Record<string,string[]> = {
 "Your knowledge, conversations and automation":["你的知识、对话与自动化","ナレッジ、会話、自動化"],
 "ready": [
  "已就绪",
  "準備済み"
 ],
 "active in returned runs": [
  "正在运行",
  "実行中"
 ],
 "Not provided": [
  "未提供",
  "未登録"
 ],
 "Checking sign-in methods…": [
  "正在检查登录方式…",
  "ログイン方法を確認中…"
 ],
 "Checking authenticator status…": [
  "正在检查验证器状态…",
  "認証アプリの状態を確認中…"
 ],
 "Authenticator status is unavailable. Open sign-in settings to manage it.": [
  "无法获取验证器状态。请打开登录设置进行管理。",
  "認証アプリの状態を取得できません。ログイン設定で管理してください。"
 ],
 "Could not open the account action. Try again.": [
  "无法打开账户操作，请重试。",
  "アカウント操作を開始できません。もう一度お試しください。"
 ],
 "Your question": [
  "你的问题",
  "質問内容"
 ],
 "Add any original files again using the attachment picker.": [
  "请重新添加原始附件。",
  "元の添付ファイルを再度選択してください。"
 ],
 "Ollama · Local": [
  "Ollama · 本地",
  "Ollama・ローカル"
 ],
 "Custom Python": [
  "自定义 Python",
  "カスタム Python"
 ],
 "Answers use only authorized uploaded documents, with source citations.": [
  "仅使用有权访问的上传文档回答，并标注来源。",
  "アクセス権のある文書だけを使い、出典を示します。"
 ],
 "LangGraph uses rule-based routing between documents, calculator and general AI. Web search is disabled.": [
  "LangGraph 按规则选择文档、计算器或通用 AI。网页搜索已关闭。",
  "LangGraph はルールに従って文書、計算機、一般 AI を使い分けます。ウェブ検索は無効です。"
 ],
 "Agentic mode chooses a read-only tool: knowledge search or calculator.": [
  "智能体模式选择只读工具进行知识检索或计算。",
  "エージェントは読み取り専用のナレッジ検索か計算機を選択します。"
 ],
 "Auto saves clear, non-sensitive facts explicitly stated in your messages. Temporary files and AI replies are excluded. Review or delete memories below.": [
  "自动保存你明确陈述的非敏感事实，排除临时文件和 AI 回复。可在下方查看或删除记忆。",
  "明示した機密性のない情報を自動保存します。一時ファイルと AI の回答は対象外です。下で確認や削除ができます。"
 ],
 "Conversation actions": [
  "对话操作",
  "会話の操作"
 ],
 "Collapse conversations": [
  "收起对话",
  "会話を折りたたむ"
 ],
 "Expand conversations": [
  "展开对话",
  "会話を展開"
 ],
 "Exit selection": [
  "退出选择",
  "選択を終了"
 ],
 "Rename conversation": [
  "重命名对话",
  "会話名を変更"
 ],
 "Improve title (quick)": [
  "快速优化标题",
  "タイトルを簡易修正"
 ],
 "Suggest title with local AI": [
  "使用本地 AI 建议标题",
  "ローカル AI でタイトルを提案"
 ],
 "Delete memory": [
  "删除记忆",
  "メモリを削除"
 ],
 "New memory": [
  "新记忆",
  "新しいメモリ"
 ],
 "No application roles": [
  "无应用角色",
  "アプリのロールなし"
 ],
 "Billing": [
  "账单",
  "請求"
 ],
 "Advanced": [
  "高级",
  "詳細"
 ],
 "Deep": [
  "深度",
  "深層"
 ],
 "Standard": [
  "标准",
  "標準"
 ],
 "Semantic": [
  "语义",
  "意味ベース"
 ],
 "Hierarchical": [
  "分层",
  "階層型"
 ],
 "Text splitter": [
  "文本分割器",
  "テキスト分割"
 ],
 "Default chunk size": [
  "默认分块大小",
  "標準チャンクサイズ"
 ],
 "Default overlap": [
  "默认重叠长度",
  "標準の重複幅"
 ],
 "Vector database": [
  "向量数据库",
  "ベクトルデータベース"
 ],
 "Extract": [
  "提取",
  "抽出"
 ],
 "Clean": [
  "清理",
  "整形"
 ],
 "Split": [
  "分割",
  "分割"
 ],
 "Embed": [
  "嵌入",
  "埋め込み"
 ],
 "Store": [
  "存储",
  "保存"
 ],
 "Langflow answers using only your authorized Knowledge Base documents. Responses are temporary and are not saved to conversation history.": [
  "Langflow 仅使用有权访问的知识库文档回答。回答不会保存到对话历史。",
  "Langflow はアクセス権のある文書だけで回答します。回答は会話履歴に残りません。"
 ],
 "Home": [
  "首页",
  "ホーム"
 ],
 "Workspace": [
  "工作区",
  "ワークスペース"
 ],
 "Workspace navigation": [
  "工作区导航",
  "ナビゲーション"
 ],
 "Private workspace": [
  "私人工作区",
  "個人ワークスペース"
 ],
 "Knowledge & AI automation": [
  "知识与 AI 自动化",
  "ナレッジと AI 自動化"
 ],
 "AI Assistant": [
  "AI 助手",
  "AI アシスタント"
 ],
 "Knowledge Library": [
  "知识库",
  "ナレッジライブラリ"
 ],
 "Create Studio": [
  "创作工作室",
  "作成スタジオ"
 ],
 "Automation": [
  "自动化",
  "自動化"
 ],
 "Engineering tools": [
  "工程工具",
  "開発ツール"
 ],
 "AI Engineering": [
  "AI 工程",
  "AI 開発"
 ],
 "Operations": [
  "运维",
  "運用"
 ],
 "Retrieval Lab": [
  "检索实验室",
  "検索ラボ"
 ],
 "Evaluation": [
  "评估",
  "評価"
 ],
 "Benchmarks": [
  "基准测试",
  "ベンチマーク"
 ],
 "Observability": [
  "可观测性",
  "可観測性"
 ],
 "Diagnostics": [
  "诊断",
  "診断"
 ],
 "Integrations": [
  "集成",
  "連携"
 ],
 "Menu": [
  "菜单",
  "メニュー"
 ],
 "Close menu": [
  "关闭菜单",
  "メニューを閉じる"
 ],
 "Expand navigation": [
  "展开导航",
  "ナビを展開"
 ],
 "Collapse navigation": [
  "收起导航",
  "ナビを折りたたむ"
 ],
 "Account": [
  "账户",
  "アカウント"
 ],
 "Account menu": [
  "账户菜单",
  "アカウントメニュー"
 ],
 "Account settings": [
  "账户设置",
  "アカウント設定"
 ],
 "Account security": [
  "账户安全",
  "アカウントのセキュリティ"
 ],
 "Signed in as": [
  "当前用户",
  "ログイン中"
 ],
 "Sign out": [
  "退出登录",
  "ログアウト"
 ],
 "Back to workspace": [
  "返回工作区",
  "ワークスペースに戻る"
 ],
 "Personal information": [
  "个人信息",
  "個人情報"
 ],
 "Username": [
  "用户名",
  "ユーザー名"
 ],
 "First name": [
  "名",
  "名"
 ],
 "Last name": [
  "姓",
  "姓"
 ],
 "Email address": [
  "邮箱地址",
  "メールアドレス"
 ],
 "Email verification": [
  "邮箱验证",
  "メール認証"
 ],
 "Verified": [
  "已验证",
  "認証済み"
 ],
 "Unverified": [
  "未验证",
  "未認証"
 ],
 "Not verified": [
  "未验证",
  "未認証"
 ],
 "Edit profile": [
  "编辑个人资料",
  "プロフィールを編集"
 ],
 "Sign-in methods": [
  "登录方式",
  "ログイン方法"
 ],
 "Manage your password and authenticator app.": [
  "管理密码和身份验证器。",
  "パスワードと認証アプリを管理します。"
 ],
 "Change password": [
  "修改密码",
  "パスワードを変更"
 ],
 "Set up authenticator": [
  "设置身份验证器",
  "認証アプリを設定"
 ],
 "Set up an authenticator app": [
  "设置身份验证器应用",
  "認証アプリの設定"
 ],
 "Set up two-factor authentication": [
  "设置双重验证",
  "二要素認証を設定"
 ],
 "Remove authenticator": [
  "移除身份验证器",
  "認証アプリを削除"
 ],
 "Manage authenticators and backup codes": [
  "管理验证器和备用码",
  "認証アプリとバックアップコードを管理"
 ],
 "Skip for now": [
  "暂时跳过",
  "今はスキップ"
 ],
 "Add a verification code to future sign-ins. You can also set this up later from your account menu.": [
  "以后登录时使用验证码。你也可以稍后在账户菜单中设置。",
  "次回からログイン時に認証コードを使います。後でアカウントメニューから設定することもできます。"
 ],
 "WORKSPACE / OVERVIEW": [
  "工作区概览",
  "ワークスペース概要"
 ],
 "Your workspace": [
  "我的工作区",
  "マイワークスペース"
 ],
 "Manage your knowledge, AI conversations, artifacts and automated workflows.": [
  "管理知识、AI 对话、生成文件和自动化工作流。",
  "ナレッジ、AI との会話、生成ファイル、自動ワークフローを管理します。"
 ],
 "Last updated:": [
  "上次更新：",
  "最終更新："
 ],
 "Showing your latest workspace statistics.": [
  "以下是最新的工作区统计数据。",
  "最新のワークスペース統計を表示しています。"
 ],
 "Refresh overview": [
  "刷新概览",
  "概要を更新"
 ],
 "Load overview": [
  "加载概览",
  "概要を読み込む"
 ],
 "Loading snapshot…": [
  "正在加载…",
  "読み込み中…"
 ],
 "Refreshing your workspace statistics…": [
  "正在刷新统计数据…",
  "統計を更新中…"
 ],
 "Preparing your workspace statistics…": [
  "正在准备统计数据…",
  "統計を準備中…"
 ],
 "Stop loading": [
  "停止加载",
  "読み込みを停止"
 ],
 "Documents": [
  "文档",
  "ドキュメント"
 ],
 "Conversations": [
  "对话",
  "会話"
 ],
 "Artifacts": [
  "生成文件",
  "生成ファイル"
 ],
 "Workflow runs": [
  "工作流运行记录",
  "ワークフロー実行履歴"
 ],
 "Records returned": [
  "返回的记录数",
  "取得した件数"
 ],
 "No snapshot available": [
  "暂无数据",
  "データなし"
 ],
 "Open": [
  "打开",
  "開く"
 ],
 "Workspace activity": [
  "工作区活动",
  "ワークスペースの利用状況"
 ],
 "Counts in the loaded collections, not necessarily account totals.": [
  "仅统计已加载的记录，可能与账户总数不同。",
  "読み込んだ件数はアカウントの総数と異なる場合があります。"
 ],
 "Knowledge & activity": [
  "知识与活动",
  "ナレッジと利用状況"
 ],
 "Activity in the latest loaded records.": [
  "最近加载的记录中的活动。",
  "直近に取得した記録の利用状況です。"
 ],
 "Ready documents": [
  "就绪文档",
  "準備済みの文書"
 ],
 "Queued / running generation jobs": [
  "排队或运行中的生成任务",
  "待機中・実行中の生成ジョブ"
 ],
 "Returned generation job records": [
  "已加载的生成记录",
  "取得した生成ジョブ"
 ],
 "Active workflow runs returned": [
  "已加载的运行中工作流",
  "取得した実行中のワークフロー"
 ],
 "Open diagnostics →": [
  "打开诊断 →",
  "診断を開く →"
 ],
 "AI settings": [
  "AI 设置",
  "AI 設定"
 ],
 "Configured model and provider.": [
  "已配置的模型和服务商。",
  "設定済みのモデルとプロバイダーです。"
 ],
 "Provider": [
  "服务商",
  "プロバイダー"
 ],
 "Model": [
  "模型",
  "モデル"
 ],
 "Connectivity": [
  "连接状态",
  "接続状況"
 ],
 "Not tested by overview": [
  "概览未检测连接",
  "概要では未確認"
 ],
 "View system details →": [
  "查看系统详情 →",
  "システム詳細を表示 →"
 ],
 "Quick actions": [
  "快捷操作",
  "クイック操作"
 ],
 "Open the existing workspace tools.": [
  "打开工作区工具。",
  "ワークスペースのツールを開きます。"
 ],
 "Ask questions and view conversations": [
  "提问并查看对话",
  "質問と会話履歴の確認"
 ],
 "Manage and index your documents": [
  "管理文档并建立索引",
  "文書の管理と索引作成"
 ],
 "Generate and manage artifacts": [
  "生成和管理文件",
  "ファイルの生成と管理"
 ],
 "Configure and run AI workflows": [
  "配置和运行 AI 工作流",
  "AI ワークフローの設定と実行"
 ],
 "Compare retrieval profiles": [
  "比较检索配置",
  "検索設定を比較"
 ],
 "System readiness": [
  "系统就绪状态",
  "システムの準備状況"
 ],
 "Unavailable": [
  "不可用",
  "利用不可"
 ],
 "Conversation History & AI Memory": [
  "对话历史与 AI 记忆",
  "会話履歴と AI メモリ"
 ],
 "Framework": [
  "框架",
  "フレームワーク"
 ],
 "Mode": [
  "模式",
  "モード"
 ],
 "Retrieval profile": [
  "检索配置",
  "検索設定"
 ],
 "Auto · Smart routing": [
  "自动 · 智能路由",
  "自動・スマートルーティング"
 ],
 "Standard (existing)": [
  "标准（现有）",
  "標準（既存）"
 ],
 "Standard RAG": [
  "标准 RAG",
  "標準 RAG"
 ],
 "Agentic · Read-only": [
  "智能体 · 只读",
  "エージェント・読み取り専用"
 ],
 "Auto chooses between general AI knowledge and your indexed documents. Web search is disabled; document citations appear when used.": [
  "自动选择通用 AI 知识或已索引文档。网页搜索已关闭，使用文档时会显示引用。",
  "AI の一般知識と索引済み文書を自動で使い分けます。ウェブ検索は無効です。文書を使うと出典を表示します。"
 ],
 "AI details": [
  "AI 详情",
  "AI の詳細"
 ],
 "You": [
  "你",
  "あなた"
 ],
 "AI Assistant ·": [
  "AI 助手 ·",
  "AI アシスタント ·"
 ],
 "Edit message": [
  "编辑消息",
  "メッセージを編集"
 ],
 "Save and resend": [
  "保存并重新发送",
  "保存して再送信"
 ],
 "Cancel edit": [
  "取消编辑",
  "編集をキャンセル"
 ],
 "Stop generation": [
  "停止生成",
  "生成を停止"
 ],
 "Send": [
  "发送",
  "送信"
 ],
 "Working...": [
  "处理中…",
  "処理中…"
 ],
 "Please wait...": [
  "请稍候…",
  "お待ちください…"
 ],
 "Ask a general question or about your documents...": [
  "提出一般问题或询问文档内容…",
  "一般的な質問や文書に関する質問を入力…"
 ],
 "📎 Add files (": [
  "📎 添加文件 (",
  "📎 ファイルを追加 ("
 ],
 "/3; max 5 MiB each, 10 MiB total)": [
  "/3，每个最多 5 MiB，共 10 MiB)",
  "/3、各 5 MiB、合計 10 MiB まで)"
 ],
 "AI Memory (": [
  "AI 记忆 (",
  "AI メモリ ("
 ],
 "· private to your account": [
  "· 仅自己可见",
  "・本人のみ閲覧可能"
 ],
 "Memory mode": [
  "记忆模式",
  "メモリモード"
 ],
 "Manual": [
  "手动",
  "手動"
 ],
 "Auto": [
  "自动",
  "自動"
 ],
 "Manual only saves memories when you click Remember.": [
  "手动模式下，点击“记住”才会保存记忆。",
  "手動モードでは「記憶する」を押したときだけ保存します。"
 ],
 "Remember: My project uses Keycloak...": [
  "记住：我的项目使用 Keycloak…",
  "記憶する内容：私のプロジェクトは Keycloak を使用…"
 ],
 "Remember": [
  "记住",
  "記憶する"
 ],
 "Saved memories (": [
  "已保存的记忆 (",
  "保存済みメモリ ("
 ],
 "New conversation": [
  "新对话",
  "新しい会話"
 ],
 "+ New conversation": [
  "+ 新对话",
  "+ 新しい会話"
 ],
 "Search conversations": [
  "搜索对话",
  "会話を検索"
 ],
 "Find by title": [
  "按标题搜索",
  "タイトルで検索"
 ],
 "Folders": [
  "文件夹",
  "フォルダー"
 ],
 "+ Folder": [
  "+ 文件夹",
  "+ フォルダー"
 ],
 "Organize titles": [
  "整理标题",
  "タイトルを整理"
 ],
 "▤ All conversations": [
  "▤ 所有对话",
  "▤ すべての会話"
 ],
 "◇ Unfiled": [
  "◇ 未分类",
  "◇ 未分類"
 ],
 "No folders yet": [
  "暂无文件夹",
  "フォルダーはありません"
 ],
 "▣ Archived conversations": [
  "▣ 已归档的对话",
  "▣ アーカイブした会話"
 ],
 "Rename folder": [
  "重命名文件夹",
  "フォルダー名を変更"
 ],
 "Delete folder": [
  "删除文件夹",
  "フォルダーを削除"
 ],
 "Move to folder": [
  "移至文件夹",
  "フォルダーに移動"
 ],
 "Pinned": [
  "已置顶",
  "固定済み"
 ],
 "Pin": [
  "置顶",
  "固定"
 ],
 "Unpin": [
  "取消置顶",
  "固定を解除"
 ],
 "Archive": [
  "归档",
  "アーカイブ"
 ],
 "Archived": [
  "已归档",
  "アーカイブ済み"
 ],
 "Restore": [
  "恢复",
  "復元"
 ],
 "Delete": [
  "删除",
  "削除"
 ],
 "Rename": [
  "重命名",
  "名前を変更"
 ],
 "Retry": [
  "重试",
  "再試行"
 ],
 "Refresh": [
  "刷新",
  "更新"
 ],
 "Cancel": [
  "取消",
  "キャンセル"
 ],
 "Save": [
  "保存",
  "保存"
 ],
 "Close": [
  "关闭",
  "閉じる"
 ],
 "Remove": [
  "移除",
  "削除"
 ],
 "Preview": [
  "预览",
  "プレビュー"
 ],
 "Download": [
  "下载",
  "ダウンロード"
 ],
 "Showing": [
  "显示",
  "表示中"
 ],
 "Per page": [
  "每页",
  "表示件数"
 ],
 "First": [
  "首页",
  "先頭"
 ],
 "Previous": [
  "上一页",
  "前へ"
 ],
 "Page": [
  "页码",
  "ページ"
 ],
 "of": [
  "/",
  "/"
 ],
 "Next": [
  "下一页",
  "次へ"
 ],
 "Last": [
  "末页",
  "最後"
 ],
 "loaded records": [
  "条已加载记录",
  "件の取得済みレコード"
 ],
 "Chat attachments are temporary. Original uploaded files are not stored; source excerpts may remain in saved messages. Use Knowledge Base for persistent document indexing.": [
  "聊天附件仅供临时使用。系统不保留原始文件，但保存的消息可能包含摘录。请使用知识库长期索引文档。",
  "添付ファイルは一時的に使用します。元ファイルは保存しませんが、抜粋は会話に残ることがあります。継続的な索引作成にはナレッジライブラリを使ってください。"
 ],
 "Today": [
  "今天",
  "今日"
 ],
 "Yesterday": [
  "昨天",
  "昨日"
 ],
 "Previous 7 days": [
  "过去 7 天",
  "過去 7 日間"
 ],
 "Older": [
  "更早",
  "それ以前"
 ],
 "Documents loaded": [
  "已加载文档",
  "読み込み済み文書"
 ],
 "Indexed chunks (loaded)": [
  "已索引的分块",
  "索引済みチャンク"
 ],
 "Upload knowledge document": [
  "上传知识文档",
  "文書をアップロード"
 ],
 "Upload": [
  "上传",
  "アップロード"
 ],
 "Advanced ingestion settings": [
  "高级导入设置",
  "取り込みの詳細設定"
 ],
 "Test semantic retrieval": [
  "测试语义检索",
  "意味検索をテスト"
 ],
 "My documents (": [
  "我的文档 (",
  "マイドキュメント ("
 ],
 "Search documents": [
  "搜索文档",
  "文書を検索"
 ],
 "Status": [
  "状态",
  "状態"
 ],
 "All statuses": [
  "全部状态",
  "すべての状態"
 ],
 "Document details": [
  "文档详情",
  "文書の詳細"
 ],
 "Find by filename": [
  "按文件名搜索",
  "ファイル名で検索"
 ],
 "Create something new": [
  "创建新文件",
  "新規作成"
 ],
 "AI Provider": [
  "AI 服务商",
  "AI プロバイダー"
 ],
 "File format": [
  "文件格式",
  "ファイル形式"
 ],
 "Filename (optional)": [
  "文件名（选填）",
  "ファイル名（任意）"
 ],
 "Describe what you want to create": [
  "描述要创建的内容",
  "作成したい内容を入力"
 ],
 "Reference attachments (optional)": [
  "参考附件（选填）",
  "参考ファイル（任意）"
 ],
 "Generate file": [
  "生成文件",
  "ファイルを生成"
 ],
 "Generating...": [
  "生成中…",
  "生成中…"
 ],
 "Generated files (": [
  "生成的文件 (",
  "生成ファイル ("
 ],
 "Generated files": [
  "生成的文件",
  "生成ファイル"
 ],
 "Search files": [
  "搜索文件",
  "ファイルを検索"
 ],
 "Format": [
  "格式",
  "形式"
 ],
 "All formats": [
  "全部格式",
  "すべての形式"
 ],
 "New filename": [
  "新文件名",
  "新しいファイル名"
 ],
 "Generation history (": [
  "生成历史 (",
  "生成履歴 ("
 ],
 "Job status": [
  "任务状态",
  "ジョブの状態"
 ],
 "All history": [
  "全部记录",
  "全履歴"
 ],
 "Request cancel": [
  "请求取消",
  "キャンセルをリクエスト"
 ],
 "Auto select": [
  "自动选择",
  "自動選択"
 ],
 "Generated code is not executed. Review and test generated files before use.": [
  "系统不会执行生成的代码。使用前请检查并测试文件。",
  "生成コードは実行されません。使用前にファイルを確認し、テストしてください。"
 ],
 "Workflow definitions": [
  "工作流定义",
  "ワークフロー定義"
 ],
 "Workflow type": [
  "工作流类型",
  "ワークフローの種類"
 ],
 "Template": [
  "模板",
  "テンプレート"
 ],
 "Human approval": [
  "人工审批",
  "手動承認"
 ],
 "Workflow steps": [
  "工作流步骤",
  "ワークフローの手順"
 ],
 "New workflow name": [
  "新工作流名称",
  "新しいワークフロー名"
 ],
 "Create draft": [
  "创建草稿",
  "下書きを作成"
 ],
 "Workflow": [
  "工作流",
  "ワークフロー"
 ],
 "Select a workflow": [
  "选择工作流",
  "ワークフローを選択"
 ],
 "Version": [
  "版本",
  "バージョン"
 ],
 "Select version": [
  "选择版本",
  "バージョンを選択"
 ],
 "Create new version": [
  "创建新版本",
  "新しいバージョンを作成"
 ],
 "Start a run": [
  "开始运行",
  "実行を開始"
 ],
 "Question": [
  "问题",
  "質問"
 ],
 "Start local workflow": [
  "启动本地工作流",
  "ローカルワークフローを開始"
 ],
 "Run history": [
  "运行历史",
  "実行履歴"
 ],
 "Run": [
  "运行",
  "実行"
 ],
 "Run detail": [
  "运行详情",
  "実行の詳細"
 ],
 "Approve": [
  "批准",
  "承認"
 ],
 "Reject": [
  "拒绝",
  "却下"
 ],
 "Sources": [
  "来源",
  "出典"
 ],
 "AI Retrieval Lab": [
  "AI 检索实验室",
  "AI 検索ラボ"
 ],
 "Comparison configuration": [
  "对比设置",
  "比較設定"
 ],
 "Document scope": [
  "文档范围",
  "文書の範囲"
 ],
 "Clear filters": [
  "清除筛选",
  "フィルターを解除"
 ],
 "Measured results": [
  "实测结果",
  "測定結果"
 ],
 "Metric": [
  "指标",
  "指標"
 ],
 "AI Evaluation": [
  "AI 评估",
  "AI 評価"
 ],
 "AI Quality Engineering": [
  "AI 质量工程",
  "AI 品質管理"
 ],
 "Evaluation datasets": [
  "评估数据集",
  "評価データセット"
 ],
 "Published version": [
  "已发布版本",
  "公開バージョン"
 ],
 "Select a dataset": [
  "选择数据集",
  "データセットを選択"
 ],
 "Dataset name": [
  "数据集名称",
  "データセット名"
 ],
 "Start evaluation": [
  "开始评估",
  "評価を開始"
 ],
 "Frameworks": [
  "框架",
  "フレームワーク"
 ],
 "Job history": [
  "任务历史",
  "ジョブ履歴"
 ],
 "Job detail": [
  "任务详情",
  "ジョブの詳細"
 ],
 "AI Framework Benchmarks": [
  "AI 框架基准测试",
  "AI フレームワークのベンチマーク"
 ],
 "Benchmark configuration": [
  "基准测试设置",
  "ベンチマーク設定"
 ],
 "Benchmark results": [
  "基准测试结果",
  "ベンチマーク結果"
 ],
 "Performance overview": [
  "性能概览",
  "性能の概要"
 ],
 "Execution order": [
  "执行顺序",
  "実行順序"
 ],
 "System health": [
  "系统健康状态",
  "システムの稼働状況"
 ],
 "System Integration Readiness": [
  "系统集成状态",
  "システム連携の準備状況"
 ],
 "Refresh diagnostics": [
  "刷新诊断",
  "診断を更新"
 ],
 "Refresh readiness": [
  "刷新就绪状态",
  "準備状況を更新"
 ],
 "Refresh view": [
  "刷新视图",
  "表示を更新"
 ],
 "Performance breakdown": [
  "性能明细",
  "性能の内訳"
 ],
 "Saved execution traces": [
  "已保存的执行跟踪",
  "保存済みの実行トレース"
 ],
 "Durable Agent Observability": [
  "持久化智能体监控",
  "永続エージェントの監視"
 ],
 "Retrieval": [
  "检索",
  "検索"
 ],
 "Generation": [
  "生成",
  "生成"
 ],
 "Total execution": [
  "总执行时间",
  "総実行時間"
 ],
 "Retrieved chunks": [
  "检索到的分块",
  "検索したチャンク"
 ],
 "Loading account permissions…": [
  "正在加载账户权限…",
  "アカウント権限を読み込み中…"
 ]
}
const key='rag.interface.language'
type Lang='en'|'zh-CN'|'ja'
function read():Lang {
 try {const v=localStorage.getItem(key);if(v==='zh-CN'||v==='ja') return v} catch {}
 return 'en'
}
let current=read()
if(typeof document!=='undefined')document.documentElement.lang=current
const listeners=new Set<()=>void>()
function subscribe(fn:()=>void){listeners.add(fn);return ()=>{listeners.delete(fn)}}
export function useRagLanguage(){return useSyncExternalStore(subscribe,()=>current)}
export function ragText(en:string):string{
 return current==='en'?en:dictionary[en]?.[current==='ja'?1:0]??en
}
export function ragUpdatedAt(iso:string){
 const date=new Date(iso)
 if(current!=='en')return date.toLocaleString(current,{year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})
 return date.toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'})+', '+date.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',hour12:true})
}
export function LanguageMenu(){
 const value=useRagLanguage()
 return <select className="rag-language-picker" aria-label="Language / 语言 / 言語" value={value} style={{width:'auto',maxWidth:'29vw',minWidth:0,padding:'6px',background:'#111a2b',color:'#f0f5ff',border:'1px solid #566282',borderRadius:7,fontSize:14}} onChange={e=>{
 current=e.currentTarget.value as Lang
 if(typeof document!=='undefined')document.documentElement.lang=current
 try{localStorage.setItem(key,current)}catch{}
 listeners.forEach(fn=>fn())
 }}>
 <option lang="en" value="en">English</option>
 <option lang="zh-CN" value="zh-CN">简体中文</option>
 <option lang="ja" value="ja">日本語</option>
 </select>
}
