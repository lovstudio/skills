# Skill Group Composition

## Nearby Skills Inspected

lov-describe-image 能描述图像，调用外部视觉服务。lov-image-translation-errata 需要可读原文和译文。lov-hanzi-lens 解释已知汉字。lov-wdb-cli 查询本地记录。

## Atomic Handoffs

用户指定的本地图像是唯一输入证据。lov-mosaic-reader 负责测量、候选和留空。没有自动上下游调用。lov-branding-consistency 仅用于说明文字，不改引文。

## Overlap Decisions

上述能力均不进行本地网格测量和逐字反证。原始数据库、外部视觉接口及其他会话不参与。

## Composition Decision

Single Skill。网格、字形、候选和误差共用同一图像的坐标和颜色，合起来回答一个识别问题。
