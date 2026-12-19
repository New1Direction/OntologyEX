<div align="center">

<img src="../media/banner.svg" alt="OntologyEX は決済・返金・入金フローを依存サービスや外部プロバイダへソース行単位でマッピングします。" width="100%">

**コードベースから「ビジネスの仕組み」を解明する——すべての根拠をソース行番号付きで提示し、5層の検証で裏付け。**

[English](../../README.md) · [简体中文](README.zh-CN.md) · **日本語** · [한국어](README.ko-KR.md)

**[Next.js + Stripe ライブ例を開く](https://new1direction.github.io/OntologyEX/docs/examples/nextjs-subscription-payments.html)** ·
**[Saleor EC ライブ例を開く](https://new1direction.github.io/OntologyEX/docs/examples/saleor.html)** ·
**[ドキュメント](../README.md)**

</div>

---

## なぜ `grep` や純粋な AST コードグラフだけでは不十分なのか？

<img src="../media/before-after.svg" alt="従来の grep / AST のみのグラフと OntologyEX の比較" width="100%">

一般的なコードグラフは「どのファイルがどの関数を呼ぶか」は示せても、次の問いには答えられません。
- **お金と顧客体験はどう動くか？** 決済 Webhook から DB 更新、画面表示までのどこで障害が起き得るか。
- **その AI ツール呼び出しは業務ルール内か？** 返金上限が `2,000` から `1,000` に変更された際、`PreToolUse` ガードレールが規約違反の実行を事前にブロック。
- **ソースに書かれていない未決事項は何か？** `check_answerable` が推測・ハルシネーションを防ぎ、`OPEN_QUESTION` をソース行番号付きで明示。
- **承認済みの設計・コンプライアンス証跡が陳腐化していないか？** 人間の承認は参照ファイルの **SHA-256 ウォーターマーク**を記録し、1バイトでもコードが変われば自動的に `INFERRED`（再確認待ち）へ降格。

## クイックスタート（30秒）

### 1. コーディングエージェントに渡すだけ（Claude Code / Cursor / Codex / Windsurf）

> Use https://github.com/New1Direction/OntologyEX to give me an overview of this repository and the business behind it.

ターゲットコードを実行せず読み取り専用で解析し、顧客・資金フロー・主要ジャーニー・障害ポイント・未解決の論点を1枚のオフライン HTML にまとめます。

### 2. 2行でローカル Control Room を起動・スキルを導入

Python 3.11 以上に対応：

```bash
uv tool install git+https://github.com/New1Direction/OntologyEX.git
ontologyex up --repo /path/to/your/repo
ontologyex install --project /path/to/your/repo --hosts all
```

- **`/business` & `/twin`**：業務アクションが依存するサービス・外部サプライヤの可視化と障害シミュレーション。
- **`/command` & `/digest`**：根拠と反証条件付きの優先度ランキング、週次ドリフトダイジェスト。
- **`/compliance` & `/owners`**：SOC 2 / PCI DSS / HIPAA / GDPR の証跡行マッピングと `CODEOWNERS` ギャップ検出。
- **`/impact`**：ルートハンドラ単位で絞り込まれた変更影響範囲（Blast Radius）の追跡。

### 3. MCP サーバー（19ツール）と GitHub Action

```bash
ontologyex mcp --control-room http://127.0.0.1:8765 --agent claude --operator "Your Name"
```

Pull Request ごとにビジネス・コンプライアンスの影響範囲を自動出力：

```yaml
- uses: New1Direction/OntologyEX@main
  with:
    base-ref: origin/main
    head-ref: HEAD
```

## 5つの方法で徹底検証（Verified Five Ways）

| レイヤー | 検証内容 |
|---|---|
| **Golden フィクスチャ** | 固定 Git 履歴を持つ 3 リポジトリ・19 出力をピン留め。意図しない回答変化を CI で即座に検出。 |
| **Rust ≡ Python 差分検証** | リポジトリ探索、OTLP トレース受信（Rust で **231万 spans/s**）、3,000 件のランダム決定バッチで完全一致を確認。 |
| **Lean 4 定理証明** | **122 の定理**によりヘルス集約、証拠グレード（G0–G4）、ウォーターマーク降格、古い画面からの更新拒否を証明。 |
| **Bend 法則チェック** | Bend 証明器でビジネス集約と決定ルールを再検証。 |
| **Rattle + AnTT デュアルカーネル検証** | AnTT `judge` + Aeneas/Lean 検証済み `proved` カーネル（公理ゼロ・3,976 項目）、`rattle-gate` 5段階ミューテーション敵対テスト、**1,781 行の正規形適合テーブル**（[`proofs/rattle/`](../../proofs/rattle/README.md)）。 |

## ライセンス

[MIT](../../LICENSE) © 2026 New1Direction
