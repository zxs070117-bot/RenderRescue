# GitHub repository details

## Description

Recover interrupted Blender image sequences without overwriting originals. Find missing or damaged frames, merge renders from multiple computers, switch drives and export MP4 previews.

## Topics

blender, rendering, image-sequence, render-recovery, animation, cycles, ffmpeg, video-preview, python, cli, offline

## 中文简介

Blender 渲染中断后，逐帧检查已保存的图片，合并多台电脑的渲染结果，只补缺失和确认损坏的帧。支持换盘续传和提前导出 MP4 预览，保留所有原件。

## Release title

RenderRescue v0.2.0rc3 · Recover interrupted Blender renders

## Launch post

Blender crashed overnight. Do you know which frames actually made it to disk? RenderRescue checks your image sequence locally, finds gaps and damaged files, and lets you review what Blender will render next. In the included demo, we kept seven frames, borrowed one and rendered four to finish a twelve-frame shot. The damaged original stayed untouched.

## 中文分享文案

渲了一夜，早上发现 Blender 退了，C 盘也满了。目录里最后一张是第 533 帧，就能放心从第 534 帧继续吗？中间还可能有空文件、坏帧和漏掉的编号。

我做了 RenderRescue。它会先检查磁盘里实际保存的图片，把需要补渲的帧列出来。另一台电脑上有现成的帧，就先合并。原盘放不下，就把完整帧续传到新盘。想先看看节奏，还能把已经渲好的部分导出成无声 MP4。

随包的 12 帧示例里，有 7 张完整图片，另一个目录找回了 1 张，最后只补渲了 4 张。损坏的原件也保留了。欢迎用工程副本试试，尤其想听听 Windows 和 NVIDIA 用户的反馈。
