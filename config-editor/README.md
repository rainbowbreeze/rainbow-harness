# Sparse checkout

Reference: https://github.com/orgs/community/discussions/102639#discussioncomment-13824125

```shell
git clone --filter=blob:none --sparse https://github.com/rainbowbreeze/rainbow-harness.git
cd rainbow-harness/
git sparse-checkout set config-editor
```

To see what are the sparse files: `cat .git/info/sparse-checkout` 
